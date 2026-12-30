"""Crash-safe queue consumer that publishes at most one Admin-approved Reel per tick."""

from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path
from typing import Callable

from agentfleet_common import topics
from agentfleet_common.reels_store import ReelStore

from . import reel_planner, reel_publish

PublisherFn = Callable[[dict, dict, Path, Path], reel_publish.PublishOutcome]


def process_approved(
    reels_dir: Path,
    roster: list[dict],
    *,
    prod_dir: Path | None = None,
    publisher: PublisherFn | None = None,
    now: datetime | None = None,
    on_verified: Callable[[dict, dict, reel_publish.PublishOutcome], None] | None = None,
) -> dict:
    """Claim at most one Admin-approved Reel and publish it strictly as an end-user via Playwright.

    Safety invariants:
    - Any prior crash left in `publishing` transitions automatically to `reconcile_required`.
    - Verifies video SHA-256 integrity and active DNA + email match before opening a browser.
    - Always persists `ux-report.json` and proof/error screenshots into the Reel's local directory.
    - On uncertainty after clicking Publish (`submitted=True`), moves to `reconcile_required` (never blind retry).
    """
    store = ReelStore(Path(reels_dir))
    claimed = store.claim_next_approved(now=now)
    if claimed is None:
        return {"status": "idle", "reason": "Không có Reel nào đã được Admin duyệt chờ đăng"}

    reel_id = claimed["id"]
    topic_id = claimed.get("topic_id")
    if type(topic_id) is int and topic_id > 0:
        base_prod = Path(prod_dir) if prod_dir is not None else Path(reels_dir).parent
        if (base_prod / topics.FILE).is_file():
            topic_row = topics.get_topic(base_prod, topic_id)
            if topic_row is None:
                failed = store.fail_publish(
                    reel_id,
                    reason="Chủ đề Video đã bị xóa trong tab Chủ đề và yêu cầu",
                    submitted=False,
                    now=now,
                )
                return {"status": "publish_failed", "reel": failed}
            if topic_row["state"] != "approved":
                deferred = store.requeue_deferred(
                    reel_id,
                    reason="Chủ đề Video đang tạm dừng hoặc chưa được duyệt",
                    now=now,
                )
                return {"status": "deferred", "reel": deferred, "reason": "Chủ đề Video đang tạm dừng"}

    active = {acc["dna"]: acc for acc in reel_planner.active_accounts(roster)}
    account = active.get(claimed["dna"])
    if account is None or account.get("email") != claimed["actor_email"]:
        failed = store.fail_publish(
            reel_id,
            reason="DNA đã tắt, đổi email hoặc không còn trong danh sách roster",
            submitted=False,
            now=now,
        )
        return {"status": "publish_failed", "reel": failed}

    video_path = store.resolve_artifact(reel_id, "video")
    if video_path is None:
        failed = store.fail_publish(
            reel_id,
            reason="Không tìm thấy tệp video.mp4 để đăng",
            submitted=False,
            now=now,
        )
        return {"status": "publish_failed", "reel": failed}

    run_publish = publisher if publisher is not None else reel_publish.publish_reel_as_enduser
    with tempfile.TemporaryDirectory(prefix="nexora-reel-pub-") as tmp_dir:
        work_dir = Path(tmp_dir)
        try:
            outcome = run_publish(account, claimed, video_path, work_dir)
        except reel_publish.ReelDeferred as exc:
            # Source Mirror paused before Publish click -> return to approved for the next tick.
            deferred = store.requeue_deferred(reel_id, reason=str(exc)[:400], now=now)
            return {"status": "deferred", "reel": deferred, "reason": str(exc)[:400]}
        except reel_publish.ReelPublishError as exc:
            if exc.ux_report:
                store.record_ux_report(
                    reel_id,
                    exc.ux_report,
                    error_screenshot_src=exc.error_screenshot,
                    error_step=exc.step,
                    now=now,
                )
            failed = store.fail_publish(
                reel_id,
                reason=str(exc)[:400],
                submitted=exc.submitted,
                now=now,
            )
            return {
                "status": failed["status"],
                "reel": failed,
                "step": exc.step,
                "submitted": exc.submitted,
                "ux_status": (exc.ux_report or {}).get("status", ""),
            }
        except Exception as exc:  # noqa: BLE001 - never leave a row stuck in publishing
            failed = store.fail_publish(
                reel_id,
                reason=f"Lỗi không mong đợi khi đăng Reel: {str(exc)[:300] or type(exc).__name__}",
                submitted=False,
                now=now,
            )
            return {"status": "publish_failed", "reel": failed}

        if outcome.ux_report or outcome.proof_path:
            store.record_ux_report(
                reel_id,
                outcome.ux_report or {"status": "ok"},
                proof_src=outcome.proof_path,
                now=now,
            )
        published = store.complete_publish(
            reel_id,
            published_id=outcome.published_id,
            published_url=outcome.published_url,
            now=now,
        )
        if on_verified is not None:
            try:
                on_verified(account, published, outcome)
            except Exception:
                pass
        return {
            "status": "published",
            "reel": published,
            "ux_status": (outcome.ux_report or {}).get("status", "ok"),
        }
