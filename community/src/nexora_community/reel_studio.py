"""Hybrid Reel Studio: Agent scriptwriting + content moderation + video model + FFmpeg post-process.

The script stops at `script_review` first. Only a script the owner approved goes to the paid video model, unchanged.
Every produced Reel stops at `pending_review` in local `ReelStore` for Admin approval on Bot Hub.
"""

from __future__ import annotations

import argparse
import json
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

try:
    import fcntl
except ImportError:  # Windows, where only the tests run
    fcntl = None

from agentfleet_common import reel_qc_rules, topics
from agentfleet_common.reels_store import ReelStore

from . import agy, paths, reel_media, reel_planner, reel_providers, runtime_config

SCRIPT_KEYS = frozenset({
    "title",
    "caption",
    "hashtags",
    "hook_text",
    "duration_sec",
    "video_prompt",
    "negative_prompt",
})
DEFAULT_NEGATIVE_PROMPT = (
    "watermark, logo, signature, blurry, distorted hands, extra fingers, low quality"
)
PORTRAIT_SUFFIX = "Vertical 9:16 portrait framing, natural lighting, no watermark, no logos."


def build_script_prompt(
    account: dict,
    topic: str,
    brief: str,
    angle: str,
    *,
    qc_rules: str = "",
    facts: list[dict] | tuple[dict, ...] = (),
    rejected: list[str] | tuple[str, ...] = (),
    request: str = "",
    previous: dict | None = None,
) -> str:
    profile = account.get("profile") or {}
    clean_facts = [
        {"noi_dung": str(f.get("text") or ""), "nguon": str(f.get("url") or "")}
        for f in facts
        if isinstance(f, dict) and f.get("text")
    ]
    payload = {
        "dna": account["dna"],
        "type": account.get("type", "Personal"),
        "motivation": profile.get("motivation", ""),
        "voice": profile.get("voice", ""),
        "topic": topic,
        "angle": angle,
        "du_kien": clean_facts,
        "rejected_notes": list(rejected)[:3],
    }
    if previous:
        payload["kich_ban_truoc"] = {key: previous[key] for key in ("scenes", *sorted(SCRIPT_KEYS), "subtitles") if key in previous}
    request_block = (
        "Yêu cầu của OWNER cho riêng clip này, dòng dưới mới hơn và được ưu tiên hơn dòng trên, đứng trên góc nhìn và mọi gợi ý khác:\n"
        f"<yeu_cau_clip>\n{request.strip()}\n</yeu_cau_clip>\n"
        + ("`kich_ban_truoc` là bản OWNER vừa xem và chưa đồng ý: sửa đúng phần OWNER nêu, giữ phần còn lại nếu vẫn hợp.\n" if previous else "")
        if request.strip()
        else ""
    )
    brief_block = (
        f"Yêu cầu bắt buộc của OWNER (Markdown):\n<yeu_cau_owner>\n{brief.strip()}\n</yeu_cau_owner>\n"
        if brief.strip()
        else ""
    )
    facts_rule = (
        "Quy tắc dữ kiện bắt buộc: Mọi con số, ngày tháng, tên và sự kiện trong kịch bản, caption và phụ đề phải lấy từ "
        "`du_kien` trong DỮ LIỆU, không thêm dữ kiện nào khác. Nhắc tự nhiên tên nơi đưa tin của dữ kiện chính nếu phù hợp, không chèn link.\n"
        if clean_facts
        else ""
    )
    rules_block = (
        f"<tieu_chi_kiem_duyet_reel>\n{qc_rules.strip()}\n</tieu_chi_kiem_duyet_reel>\n"
        if qc_rules.strip()
        else ""
    )
    return (
        f"Bạn soạn kịch bản video ngắn dọc 9:16 (Reel) cho nhân vật DNA {account['dna']} trên Nexora Community.\n"
        f"{brief_block}"
        f"{request_block}"
        f"{facts_rule}"
        "OWNER không đọc tiếng Anh và sẽ duyệt kịch bản trước khi clip được tạo, nên phải ghi bằng tiếng Việt:\n"
        "- `scenes`: 1–6 phần tử theo thứ tự thời gian, phủ hết clip, mỗi phần tử gồm `start`, `end` (giây) và `what` (tối đa 300 ký tự: "
        "người xem thấy và nghe gì). Phải khớp hoàn toàn với `video_prompt`, không hứa điều `video_prompt` không có.\n"
        "- `checks`: mỗi yêu cầu của OWNER một phần tử gồm `ask` (yêu cầu) và `how` (clip đáp ứng ra sao, hoặc nói thẳng là chưa làm được và vì sao). "
        "Tối đa 8, mỗi trường tối đa 200 ký tự, rỗng nếu OWNER không nêu yêu cầu.\n"
        "Yêu cầu đa ngôn ngữ & phụ đề theo chủ đề và `<yeu_cau_owner>`:\n"
        "- Xác định ngôn ngữ chính (`language`, vd: 'vi', 'en', 'vi+en', 'es'...) và ngôn ngữ phụ đề (`subtitle_language`) "
        "theo đúng chủ đề và yêu cầu của Owner (mặc định 'vi' nếu chủ đề tiếng Việt và Owner không chỉ định ngôn ngữ khác).\n"
        "- Viết `title` (tối đa 120 ký tự), `caption` (10–950 ký tự), `hashtags` (tối đa 200 ký tự, 2–5 thẻ), "
        "`hook_text` (tối đa 70 ký tự, có thể rỗng) bằng đúng ngôn ngữ đó, giữ giọng tự nhiên của DNA, không bịa trải nghiệm.\n"
        "- Tạo mảng `subtitles` (0–6 câu ngắn bám sát nội dung video và đúng `subtitle_language`), mỗi phần tử gồm "
        "`start` (giây), `end` (giây), `text` (tối đa 120 ký tự) để dùng làm phụ đề theo nội dung video.\n"
        "Yêu cầu `video_prompt` (tiếng Anh, 20–1200 ký tự) cho mô hình tạo video:\n"
        "- Mô tả rõ khung dọc 9:16, chủ thể, thao tác, ánh sáng, âm thanh/lời thoại (đúng ngôn ngữ yêu cầu nếu có) và "
        "chỉ dẫn phụ đề khớp nội dung video nếu Owner yêu cầu hiển thị trực tiếp, không watermark/logo lạ.\n"
        "- `duration_sec` là số nguyên từ 4 đến 8 (giây).\n"
        "- `thinking` (1–3 câu tiếng Việt, tối đa 600 ký tự): giải thích ngắn gọn tư duy của Agent — vì sao chọn góc quay, "
        "nhịp dựng, ngôn ngữ và phụ đề này để khớp chủ đề, `<yeu_cau_owner>` và hồ sơ DNA.\n"
        "- Nếu `rejected_notes` không rỗng, tránh lặp lại các lỗi Owner đã từ chối ở những bản nháp trước.\n"
        f"{rules_block}"
        f"{agy.CONTENT_POLICY}\n"
        "Không gọi công cụ. Chỉ trả đúng một JSON object có các khóa: "
        "thinking, scenes, checks, language, subtitle_language, subtitles, title, caption, hashtags, hook_text, duration_sec, video_prompt, negative_prompt.\n"
        "DỮ LIỆU: " + json.dumps(payload, ensure_ascii=False)
    )


def validate_script(raw: object) -> dict:
    if not isinstance(raw, dict) or not SCRIPT_KEYS <= set(raw.keys()):
        raise ValueError("invalid_reel_script_shape")
    title = " ".join(str(raw.get("title") or "").split())
    caption = str(raw.get("caption") or "").replace("\r\n", "\n").strip()
    hashtags = " ".join(str(raw.get("hashtags") or "").split())
    hook_text = " ".join(str(raw.get("hook_text") or "").split())
    video_prompt = " ".join(str(raw.get("video_prompt") or "").split())
    negative_prompt = " ".join(str(raw.get("negative_prompt") or "").split()) or DEFAULT_NEGATIVE_PROMPT
    duration = raw.get("duration_sec")

    if not 1 <= len(title) <= 120:
        raise ValueError("invalid_reel_script_title")
    if not 10 <= len(caption) <= 950:
        raise ValueError("invalid_reel_script_caption")
    if len(hashtags) > 200:
        raise ValueError("invalid_reel_script_hashtags")
    if len(hook_text) > 70:
        raise ValueError("invalid_reel_script_hook")
    if not 20 <= len(video_prompt) <= 1200:
        raise ValueError("invalid_reel_script_video_prompt")
    if type(duration) is not int or not 4 <= duration <= 8:
        duration = 8

    thinking = str(raw.get("thinking") or "").replace("\r\n", "\n").strip()[:600]
    language = " ".join(str(raw.get("language") or "vi").split())[:24] or "vi"
    subtitle_language = " ".join(str(raw.get("subtitle_language") or language).split())[:24] or language
    raw_subs = raw.get("subtitles")
    subtitles: list[dict] = []
    if isinstance(raw_subs, list):
        for cue in raw_subs[:8]:
            if not isinstance(cue, dict):
                continue
            cue_text = " ".join(str(cue.get("text") or "").split())[:140]
            if not cue_text:
                continue
            try:
                start = max(0.0, float(cue.get("start", 0.0)))
                end = max(start + 0.4, float(cue.get("end", start + 2.5)))
            except (TypeError, ValueError):
                continue
            subtitles.append({"start": round(start, 2), "end": round(end, 2), "text": cue_text})

    scenes = []
    for scene in raw.get("scenes") if isinstance(raw.get("scenes"), list) else []:
        what = " ".join(str(scene.get("what") or "").split())[:300] if isinstance(scene, dict) else ""
        if not what or len(scenes) == 6:
            continue
        try:
            start, end = max(0.0, float(scene.get("start", 0))), min(float(duration), float(scene.get("end", duration)))
        except (TypeError, ValueError):
            start, end = 0.0, float(duration)
        scenes.append({"start": round(start, 1), "end": round(max(start, end), 1), "what": what})
    if not scenes:  # the owner could not tell what they approve
        raise ValueError("invalid_reel_script_scenes")
    checks = [{"ask": " ".join(str(c.get("ask") or "").split())[:200], "how": " ".join(str(c.get("how") or "").split())[:200]}
              for c in (raw.get("checks") if isinstance(raw.get("checks"), list) else [])[:8] if isinstance(c, dict) and c.get("ask")]

    # Enforce vertical 9:16 portrait framing & no watermarks/logos while preserving subtitle instructions.
    low_prompt = video_prompt.lower()
    if "9:16" not in low_prompt and "no watermark" not in low_prompt:
        video_prompt = f"{video_prompt.rstrip('.')}. {PORTRAIT_SUFFIX}"[:1250]

    return {
        "thinking": thinking,
        "scenes": scenes,
        "checks": checks,
        "language": language,
        "subtitle_language": subtitle_language,
        "subtitles": subtitles,
        "title": title,
        "caption": caption,
        "hashtags": hashtags,
        "hook_text": hook_text,
        "duration_sec": duration,
        "video_prompt": video_prompt,
        "negative_prompt": negative_prompt[:500],
    }


def compose_script(
    account: dict,
    topic: str,
    brief: str,
    angle: str,
    stop: threading.Event,
    *,
    qc_rules: str = "",
    facts: list[dict] | tuple[dict, ...] = (),
    rejected: list[str] | tuple[str, ...] = (),
    request: str = "",
    previous: dict | None = None,
    llm_call: Callable[[str, threading.Event], object] | None = None,
) -> dict:
    prompt = build_script_prompt(account, topic, brief, angle, qc_rules=qc_rules, facts=facts, rejected=rejected,
                                 request=request, previous=previous)
    caller = llm_call if llm_call is not None else (lambda p, s: agy.call(p, s, task="reel", dna=account["dna"]))
    try:
        return validate_script(caller(prompt, stop))
    except ValueError:  # an answer with a part missing; one more try costs far less than the owner's time
        if stop.is_set():
            raise
        return validate_script(caller(prompt, stop))


def moderate_script(
    account: dict,
    script: dict,
    stop: threading.Event,
    *,
    review_call: Callable[[str, list[dict], threading.Event], dict] | None = None,
) -> tuple[bool, str]:
    """Run CONTENT_POLICY check BEFORE paying for video generation."""
    combined = "\n".join(
        part for part in (script["title"], script["caption"], script["hashtags"], script["hook_text"], script["video_prompt"]) if part
    )
    reviewer = review_call if review_call is not None else agy.review_content
    verdicts = reviewer("Nexora Community Reel draft", [{"dna": account["dna"], "draft": {"text": combined}}], stop)
    verdict = verdicts.get(account["dna"]) if isinstance(verdicts, dict) else None
    if verdict == "allow":
        return True, "allow"
    if isinstance(verdict, dict):
        code = str(verdict.get("code") or "blocked")
        detail = str(verdict.get("fix") or verdict.get("excerpt") or "").strip()
        return False, f"{code}: {detail}" if detail else code
    return False, str(verdict or "not_reviewed")


def plan_and_queue_reel(
    roster: list[dict],
    store: ReelStore,
    *,
    slot: str = "reel-studio",
    prod_dir: Path | None = None,
    runtime_config_path: Path | None = None,
    force: bool = False,
    now: datetime | None = None,
    stop: threading.Event | None = None,
    llm_call: Callable[[str, threading.Event], object] | None = None,
) -> dict:
    cfg = runtime_config.load_runtime_config(runtime_config_path)
    plan = reel_planner.plan_next_reel(
        roster,
        store,
        prod_dir=prod_dir,
        runtime_config_path=runtime_config_path,
        force=force,
        now=now,
        stop=stop,
        llm_call=llm_call,
    )
    if plan["status"] != "planned":
        return plan
    account = plan["account"]
    draft = store.create_draft(
        dna=account["dna"],
        actor_email=account["email"],
        topic_id=plan["topic_id"],
        topic_source=plan["topic"],
        angle=plan["angle"],
        slot=slot,
        provider=cfg["reel_video_provider"],
        plan_reason=plan.get("reason", ""),
        initial_status="queued",
        now=now,
    )
    return {
        "status": "queued",
        "reel": draft,
        "topic_id": plan["topic_id"],
        "plan_reason": plan.get("reason", ""),
        "brief": plan.get("brief", ""),
    }


def _make(provider, request, folder: Path, stop: threading.Event, dna: str) -> reel_providers.VideoResult:
    """One video, recorded for the cost page of Bot Hub when it was paid for."""
    attempt = None
    if agy.USAGE and provider.provider_id == "omni":
        attempt = agy.USAGE.attempt("video", {"vendor": "gemini", "model": provider.model}, dna)
    outcome = "error"
    try:
        made = provider.generate(request, folder, stop)
        if attempt:
            attempt.observe({"usage": made.usage})
            attempt.row["cost"] = made.estimated_usd
        outcome = "ok"
        return made
    finally:
        if attempt:
            attempt.finish(outcome)


def process_next_queued_reel(
    roster: list[dict],
    store: ReelStore,
    *,
    provider_name: str | None = None,
    provider: reel_providers.VideoProvider | None = None,
    prod_dir: Path | None = None,
    runtime_config_path: Path | None = None,
    now: datetime | None = None,
    stop: threading.Event | None = None,
    llm_call: Callable[[str, threading.Event], object] | None = None,
    review_call: Callable[[str, list[dict], threading.Event], dict] | None = None,
    burn_overlay: bool = False,
    ffmpeg_bin: str | None = None,
    ffprobe_bin: str | None = None,
) -> dict:
    """One step for one Reel: write its script for the owner to read, or make the video of a script the owner approved."""
    claimed = store.claim_next_queued(now=now)
    if claimed is None:
        return {"status": "idle", "reason": "Không có Reel nào chờ viết kịch bản hoặc tạo clip"}

    reel_id = claimed["id"]
    event = stop if stop is not None else threading.Event()
    try:
        active = {acc["dna"]: acc for acc in reel_planner.active_accounts(roster)}
        account = active.get(claimed["dna"])
        if account is None or account.get("email") != claimed["actor_email"]:
            raise RuntimeError("DNA đã tắt, đổi email hoặc không còn trong roster")

        base_prod = Path(prod_dir) if prod_dir is not None else paths.prod_dir()
        topic_id = claimed.get("topic_id")
        brief = ""
        facts: list[dict] = []
        rejected: list[str] = []
        if type(topic_id) is int and topic_id > 0:
            topic_row = topics.get_topic(base_prod, topic_id)
            if topic_row is None or topic_row["kind"] != "video":
                raise RuntimeError("Chủ đề Video đã bị xóa hoặc đổi loại trước khi tạo video")
            if topic_row["state"] != "approved":
                raise RuntimeError("Chủ đề Video đang tạm dừng hoặc chưa được duyệt")
            brief = str(topic_row.get("brief") or "")
            facts = list(topic_row.get("facts") or [])
            rejected = store.rejected_notes_by_topic().get(topic_id, [])

        if claimed["script_ok"]:
            return _make_video(claimed, claimed["script"], store, event, provider_name=provider_name, provider=provider,
                               runtime_config_path=runtime_config_path, now=now, burn_overlay=burn_overlay,
                               ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)

        qc_rules_state = reel_qc_rules.read(base_prod)
        qc_rules_text = qc_rules_state["text"]
        script = compose_script(
            account,
            claimed["topic_source"],
            brief,
            claimed["angle"],
            event,
            qc_rules=qc_rules_text,
            facts=facts,
            rejected=rejected,
            request=claimed["request"],
            previous=claimed.get("script"),
            llm_call=llm_call,
        )
        script["qc_rules_custom"] = bool(qc_rules_state["custom"])
        if brief.strip():
            script["owner_brief"] = brief.strip()
        if facts:
            script["facts"] = facts

        allowed, verdict = moderate_script(account, script, event, review_call=review_call)
        if not allowed:
            failed = store.mark_generation_failed(reel_id, f"Bị chặn bởi kiểm duyệt nội dung: {verdict}", now=now)
            return {"status": "blocked", "reel": failed, "verdict": verdict}
        return {"status": "script_review", "reel": store.attach_script(reel_id, script, revision=claimed["revision"], now=now)}
    except Exception as exc:  # noqa: BLE001 - ensure DB never remains stuck in generating
        failed = store.mark_generation_failed(reel_id, str(exc)[:450] or type(exc).__name__, now=now)
        return {"status": "generation_failed", "reel": failed, "error": str(exc)[:450]}


def _make_video(claimed: dict, script: dict, store: ReelStore, event: threading.Event, *, provider_name, provider, runtime_config_path,
                now, burn_overlay, ffmpeg_bin, ffprobe_bin) -> dict:
    """The paid step. It sends the approved script as it is."""
    cfg = runtime_config.load_runtime_config(runtime_config_path)
    chosen_name = (provider_name or claimed.get("provider") or cfg["reel_video_provider"]).strip()
    video_provider = provider if provider is not None else reel_providers.get_provider(chosen_name)

    with tempfile.TemporaryDirectory(prefix="nexora-reel-gen-") as work_tmp:
        work_dir = Path(work_tmp)
        video_req = reel_providers.VideoRequest(
            prompt=script["video_prompt"],
            duration_sec=script["duration_sec"],
            aspect_ratio="9:16",
            resolution="720p",
            negative_prompt=script["negative_prompt"],
        )
        generated = _make(video_provider, video_req, work_dir / "raw", event, claimed["dna"])
        processed = reel_media.postprocess_reel(
            generated.video_path,
            work_dir / "out",
            hook_text=script["hook_text"],
            subtitles=script.get("subtitles"),
            burn_overlay=burn_overlay,
            fallback_duration=generated.duration_sec,
            ffmpeg_bin=ffmpeg_bin,
            ffprobe_bin=ffprobe_bin,
        )
        ready = store.attach_media(
            claimed["id"],
            video_src=processed["video_path"],
            poster_src=processed["poster_path"],
            duration_sec=processed["duration_sec"],
            provider=generated.provider,
            model=generated.model,
            estimated_usd=generated.estimated_usd,
            script=script,
            title=script["title"],
            caption=script["caption"],
            hashtags=script["hashtags"],
            now=now,
        )
    return {
        "status": "pending_review",
        "reel": ready,
        "postprocessed": processed["postprocessed"],
        "overlay_applied": processed["overlay_applied"],
        "subtitles_burned": processed.get("subtitles_burned", False),
    }


def _load_roster(roster_path: Path | None = None) -> list[dict]:
    target = Path(roster_path) if roster_path is not None else paths.roster_path()
    data = json.loads(target.read_text(encoding="utf-8"))
    return list(data.get("accounts") or [])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexora_community reels", description="Nexora Community Reel Studio CLI")
    sub = parser.add_subparsers(dest="action", required=True)

    sub.add_parser("status", help="Show local Reel counts, storage usage, and approved Video topics from topics.sqlite3")

    plan_cmd = sub.add_parser("plan", help="Pick 1 DNA + Admin topic and queue a Reel draft")
    plan_cmd.add_argument("--force", action="store_true", help="Ignore reel_enabled and daily quota for manual tests")
    plan_cmd.add_argument("--roster", type=Path)

    gen_cmd = sub.add_parser("generate", help="Write the scripts that wait, and make the videos of approved scripts")
    gen_cmd.add_argument("--provider", choices=("omni", "kling", "seedance", "mock"))
    gen_cmd.add_argument("--roster", type=Path)

    run_cmd = sub.add_parser("run", help="Plan (if needed), do what waits, and prune expired media")
    run_cmd.add_argument("--provider", choices=("omni", "kling", "seedance", "mock"))
    run_cmd.add_argument("--force", action="store_true")
    run_cmd.add_argument("--roster", type=Path)

    pub_cmd = sub.add_parser("publish", help="Publish 1 Admin-approved Reel via end-user Playwright + UX Probe")
    pub_cmd.add_argument("--roster", type=Path)

    prune_cmd = sub.add_parser("prune", help="Prune aged video.mp4 files for rejected/published Reels")
    prune_cmd.add_argument("--rejected-days", type=int, default=7)
    prune_cmd.add_argument("--published-days", type=int, default=30)

    opts = parser.parse_args(argv)
    store = ReelStore(paths.reels_dir())
    cfg = runtime_config.load_runtime_config()
    agy.apply_runtime(cfg)

    if opts.action == "status":
        listing = store.list_reels(limit=10)
        counts = store.topic_counts()
        video_topics = topics.offer_video(
            paths.prod_dir(),
            used_by_topic={tid: info["used"] for tid, info in counts.items()},
            rejected_by_topic=store.rejected_notes_by_topic(),
        )
        print(
            json.dumps(
                {
                    "reels_dir": str(store.root),
                    "reel_enabled": cfg["reel_enabled"],
                    "reel_video_provider": cfg["reel_video_provider"],
                    "counts": listing["counts"],
                    "storage": listing["storage"],
                    "approved_video_topics": video_topics,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if opts.action == "prune":
        print(json.dumps(store.prune_media(rejected_days=opts.rejected_days, published_days=opts.published_days), ensure_ascii=False, indent=2))
        return 0

    if opts.action == "publish":
        return _work(opts, store, cfg)
    with (store.root / "studio.lock").open("a") as lock:
        if fcntl:  # a second run would take the Reel of the first for an abandoned one
            fcntl.flock(lock, fcntl.LOCK_EX)
        return _work(opts, store, cfg)


def _work_all(roster: list[dict], store: ReelStore, provider_name: str | None) -> tuple[list[dict], int]:
    """Everything the owner asked for, also what is added meanwhile. A failed Reel waits for the owner, so this ends."""
    done = []
    while len(done) < 10 and (result := process_next_queued_reel(roster, store, provider_name=provider_name))["status"] != "idle":
        done.append(result)
        print(json.dumps({"id": result["reel"]["id"], "status": result["status"], "error": result.get("error")}, ensure_ascii=False), flush=True)
    return done, int(any(result["status"] not in ("script_review", "pending_review") for result in done))


def _work(opts, store: ReelStore, cfg: dict) -> int:
    roster = _load_roster(opts.roster)
    if opts.action in ("plan", "generate", "run"):
        agy.begin_run(f"reel-{opts.action}-{time.time_ns()}")
    if opts.action == "plan":
        result = plan_and_queue_reel(roster, store, force=opts.force)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if opts.action == "generate":
        return _work_all(roster, store, opts.provider)[1]

    if opts.action == "publish":
        from . import reel_queue

        result = reel_queue.process_approved(paths.reels_dir(), roster)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] in ("published", "idle", "deferred") else 1

    if opts.action == "run":
        plan_res = None
        if not store.list_reels(status="queued", limit=1)["items"]:
            plan_res = plan_and_queue_reel(roster, store, force=opts.force)
        done, failed = _work_all(roster, store, opts.provider)
        prune_res = store.prune_media()
        print(json.dumps({"plan": plan_res, "done": len(done), "prune": prune_res}, ensure_ascii=False, indent=2))
        return failed
    return 2
