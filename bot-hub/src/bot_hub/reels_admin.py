"""Bot Hub admin service for Community Reels review, local artifact streaming, and reel-qc.md."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from agentfleet_common import reel_qc_rules, spend, topics
from agentfleet_common.reels_store import ARTIFACT_FILENAMES, MAX_VIDEO_BYTES, ReelStore, ReelStoreError

_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")

MEDIA_TYPES = {
    "video": "video/mp4",
    "poster": "image/jpeg",
    "proof": "image/png",
    "ux_report": "application/json; charset=utf-8",
    "meta": "application/json; charset=utf-8",
    "error_screenshot": "image/png",
}


def parse_byte_range(header: str | None, total_size: int) -> tuple[int, int] | None | str:
    """Parse a single RFC 9110 byte range header.

    Returns:
      - None when no Range header is sent.
      - (start, end) inclusive tuple when satisfiable.
      - "invalid" when the header is malformed or unsatisfiable (caller should reply 416).
    """
    if not header:
        return None
    raw = header.strip()
    if "," in raw:
        return "invalid"
    match = _RANGE_RE.fullmatch(raw)
    if not match or total_size <= 0:
        return "invalid"
    start_s, end_s = match.group(1), match.group(2)
    if not start_s and not end_s:
        return "invalid"
    if not start_s:
        suffix = int(end_s)
        if suffix <= 0:
            return "invalid"
        start = max(0, total_size - suffix)
        end = total_size - 1
        return start, end
    start = int(start_s)
    if start >= total_size:
        return "invalid"
    end = total_size - 1 if not end_s else min(int(end_s), total_size - 1)
    if end < start:
        return "invalid"
    return start, end


def _read_json_safe(path: Path | None) -> dict | None:
    if path is None or path.is_symlink() or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _validate_mp4_file(path: Path) -> None:
    if path.is_symlink() or not path.is_file():
        raise ReelStoreError("Tệp video tải lên không hợp lệ.", status=400)
    size = path.stat().st_size
    if size < 16:
        raise ReelStoreError("Tệp video quá nhỏ hoặc rỗng.", status=400)
    if size > MAX_VIDEO_BYTES:
        raise ReelStoreError(f"Tệp video vượt quá giới hạn {MAX_VIDEO_BYTES // (1024 * 1024)} MB.", status=413)
    with path.open("rb") as handle:
        header = handle.read(16)
    if header[4:8] != b"ftyp":
        raise ReelStoreError("Tệp tải lên không phải định dạng MP4 hợp lệ (thiếu chữ ký ftyp).", status=400)


def _probe_and_poster(video_path: Path, work_dir: Path) -> tuple[float, Path | None]:
    """Best-effort ffprobe duration and ffmpeg poster extraction; never fails if ffmpeg is absent."""
    duration = 0.0
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        try:
            proc = subprocess.run(
                [ffprobe, "-v", "error", "-print_format", "json", "-show_format", str(video_path)],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if proc.returncode == 0:
                raw_dur = (json.loads(proc.stdout).get("format") or {}).get("duration")
                if raw_dur is not None:
                    duration = max(0.0, min(600.0, round(float(raw_dur), 2)))
        except (OSError, ValueError, subprocess.SubprocessError):
            duration = 0.0
    poster_path: Path | None = None
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        candidate = work_dir / "poster.jpg"
        try:
            proc = subprocess.run(
                [ffmpeg, "-y", "-ss", "0.5", "-i", str(video_path), "-frames:v", "1", "-q:v", "4", str(candidate)],
                capture_output=True,
                timeout=20,
                check=False,
            )
            if proc.returncode == 0 and candidate.is_file() and candidate.stat().st_size > 0:
                poster_path = candidate
        except (OSError, subprocess.SubprocessError):
            poster_path = None
    return duration, poster_path


def _summarize_qc(meta: dict | None) -> dict | None:
    if not isinstance(meta, dict):
        return None
    qc = meta.get("qc_report")
    if not isinstance(qc, dict):
        return None
    return {
        "verdict": str(qc.get("verdict") or ""),
        "score": qc.get("score"),
        "summary": str(qc.get("summary") or ""),
        "issues": list(qc.get("issues") or [])[:8],
        "attempts": int(qc.get("attempts") or 1),
        "inspected_frames": int(qc.get("inspected_frames") or 0),
        "inspector": str(qc.get("inspector") or ""),
    }


class ReelsAdmin:
    """Facade connecting Bot Hub HTTP handlers to `ReelStore` and `reel-qc.md`."""

    def __init__(self, prod_dir: Path, *, demo: bool = False) -> None:
        self.prod_dir = Path(prod_dir)
        self.demo = demo
        self.store = ReelStore(self.prod_dir / "reels")

    def _enrich_item(self, item: dict, *, include_full: bool = False) -> dict:
        reel_id = item["id"]
        meta = _read_json_safe(self.store.resolve_artifact(reel_id, "meta"))
        ux = _read_json_safe(self.store.resolve_artifact(reel_id, "ux_report"))
        enriched = dict(item)
        written = enriched.pop("script", None)
        enriched["qc_summary"] = _summarize_qc(meta)
        enriched["video_url"] = f"/api/community/reels/{reel_id}/video" if item.get("has_video") else None
        enriched["poster_url"] = f"/api/community/reels/{reel_id}/poster" if item.get("has_poster") else None
        enriched["proof_url"] = f"/api/community/reels/{reel_id}/proof" if item.get("has_proof") else None
        enriched["error_screenshot_url"] = (
            f"/api/community/reels/{reel_id}/error-screenshot/{item['error_screenshot']}"
            if item.get("error_screenshot")
            else None
        )
        if include_full:
            enriched["script"] = written or (meta.get("script") if isinstance(meta, dict) else None)
            seconds = (enriched["script"] or {}).get("duration_sec")
            enriched["clip_usd"] = self._price(seconds) if type(seconds) is int else None
            enriched["plan_reason"] = str(meta.get("plan_reason") or "") if isinstance(meta, dict) else ""
            enriched["qc_report"] = meta.get("qc_report") if isinstance(meta, dict) else None
            enriched["ux_report"] = ux
        elif ux is not None:
            enriched["ux_summary"] = {
                "status": str(ux.get("status") or ""),
                "console_errors": len(ux.get("console_errors") or []),
                "failed_requests": len(ux.get("failed_requests") or []),
                "steps": len(ux.get("steps") or []),
            }
        return enriched

    @staticmethod
    def _price(seconds: int) -> float:
        """About what a video costs. The cap of the key holds more than this back until the real price is known."""
        _, _, tokens, each = spend.MEDIA["gemini-omni-1.2-flash"]
        return round(seconds * each * tokens / 1_000_000, 2)

    def video_topics(self) -> list[dict]:
        """What the owner may ask a Reel for: approved topics with room left."""
        counts = self.store.topic_counts()
        found = topics.offer_video(self.prod_dir, used_by_topic={key: row["used"] for key, row in counts.items()}, require_sources=False)
        return [dict(id=row["id"], title=row["title"], brief=row["brief"], dnas=row["dnas"], sources=len(row["facts"])) for row in found]

    def draft(self, payload: object, accounts: list[dict]) -> dict:
        """The owner asks for one Reel. Only its script is written until they approve that."""
        data = payload if isinstance(payload, dict) else {}
        topic = next((row for row in self.video_topics() if type(data.get("topic_id")) is int and row["id"] == data["topic_id"]), None)
        if topic is None:
            raise ReelStoreError("Chủ đề Video này chưa được duyệt, đã hết hạn hoặc đã đủ số Reel.", status=409)
        account = next((row for row in accounts if row["dna"] == data.get("dna")), None)
        if account is None or topic["dnas"] and account["dna"] not in topic["dnas"]:
            raise ReelStoreError("DNA này không được giao chủ đề đã chọn.", status=400)
        return self.store.create_draft(dna=account["dna"], actor_email=account["email"], topic_id=topic["id"], topic_source=topic["title"],
                                       slot="owner", plan_reason="OWNER yêu cầu", request=data.get("request") or "")

    def list_reels(
        self,
        *,
        status: str | None = None,
        dna: str | None = None,
        query: str | None = None,
        limit: int = 50,
    ) -> dict:
        data = self.store.list_reels(status=status or None, dna=dna or None, query=query or None, limit=limit)
        items = [self._enrich_item(item, include_full=False) for item in data["items"]]
        qc_meta = reel_qc_rules.read(self.prod_dir)
        return {
            "items": items,
            "counts": data["counts"],
            "storage": data["storage"],
            "qc_rules_custom": qc_meta["custom"],
        }

    def get_detail(self, reel_id: str) -> dict:
        item = self.store.get_reel(reel_id)
        if item is None:
            raise ReelStoreError(f"Không tìm thấy Reel '{reel_id}'.", status=404)
        return self._enrich_item(item, include_full=True)

    def resolve_media(self, reel_id: str, kind: str, filename: str = "") -> tuple[Path, str] | None:
        if kind not in MEDIA_TYPES:
            raise ReelStoreError("Loại tệp không hợp lệ.", status=400)
        path = self.store.resolve_artifact(reel_id, kind, filename=filename)
        if path is None:
            return None
        return path, MEDIA_TYPES[kind]

    @staticmethod
    def _require_revision(payload: object) -> tuple[dict, int]:
        if not isinstance(payload, dict):
            raise ReelStoreError("Dữ liệu yêu cầu không hợp lệ.", status=400)
        rev = payload.get("revision")
        if type(rev) is not int or rev < 1:
            raise ReelStoreError("Thiếu mã phiên bản (revision) hợp lệ.", status=400)
        return payload, rev

    def approve(self, reel_id: str, payload: object) -> dict:
        data, rev = self._require_revision(payload)
        self.store.approve(
            reel_id,
            revision=rev,
            title=data.get("title") if "title" in data else None,
            caption=data.get("caption") if "caption" in data else None,
            hashtags=data.get("hashtags") if "hashtags" in data else None,
            review_note=str(data.get("review_note") or ""),
            place=data.get("place", "story"),
        )
        return self.get_detail(reel_id)

    def approve_script(self, reel_id: str, payload: object) -> dict:
        data, rev = self._require_revision(payload)
        self.store.approve_script(reel_id, revision=rev, **{key: data[key] for key in ("title", "caption", "hashtags", "video_prompt") if key in data})
        return self.get_detail(reel_id)

    def revise(self, reel_id: str, payload: object) -> dict:
        data, rev = self._require_revision(payload)
        self.store.revise(reel_id, revision=rev, request=data.get("request"))
        return self.get_detail(reel_id)

    def reject(self, reel_id: str, payload: object) -> dict:
        data, rev = self._require_revision(payload)
        self.store.reject(reel_id, revision=rev, review_note=str(data.get("review_note") or ""))
        return self.get_detail(reel_id)

    def cancel_approval(self, reel_id: str, payload: object) -> dict:
        _, rev = self._require_revision(payload)
        self.store.cancel_approval(reel_id, revision=rev)
        return self.get_detail(reel_id)

    def retry(self, reel_id: str, payload: object) -> dict:
        _, rev = self._require_revision(payload)
        self.store.retry(reel_id, revision=rev)
        return self.get_detail(reel_id)

    def reconcile(self, reel_id: str, payload: object) -> dict:
        data, rev = self._require_revision(payload)
        self.store.reconcile(
            reel_id,
            revision=rev,
            outcome=str(data.get("outcome") or ""),
            published_id=str(data.get("published_id") or ""),
            published_url=str(data.get("published_url") or ""),
            review_note=str(data.get("review_note") or ""),
        )
        return self.get_detail(reel_id)

    def attach_uploaded_video(self, reel_id: str, *, revision: int, video_path: Path) -> dict:
        """Attach an Owner-uploaded MP4 (exported from Google Flow OAuth) and move Reel to pending_review."""
        if type(revision) is not int or revision < 1:
            raise ReelStoreError("Thiếu mã phiên bản (revision) hợp lệ.", status=400)
        _validate_mp4_file(video_path)
        with tempfile.TemporaryDirectory(prefix="bothub-reel-upload-") as tmp:
            duration, poster_path = _probe_and_poster(video_path, Path(tmp))
            self.store.attach_media(
                reel_id,
                video_src=video_path,
                poster_src=poster_path,
                duration_sec=duration,
                provider="manual_flow",
                model="google-flow-oauth",
                estimated_usd=0.0,
                expected_revision=revision,
                mark_script_ok=True,
            )
        return self.get_detail(reel_id)

    def delete_reel(self, reel_id: str, payload: object) -> dict:
        _, rev = self._require_revision(payload)
        self.store.delete_reel(reel_id, revision=rev)
        return {"ok": True, "deleted": reel_id}

    def get_qc_rules(self) -> dict:
        return reel_qc_rules.read(self.prod_dir)

    def save_qc_rules(self, payload: object) -> dict:
        if not isinstance(payload, dict) or "text" not in payload:
            raise ValueError("Thiếu nội dung tiêu chí kiểm duyệt Reel.")
        return reel_qc_rules.save(self.prod_dir, payload["text"])


__all__ = ["ARTIFACT_FILENAMES", "MEDIA_TYPES", "ReelsAdmin", "ReelStoreError", "parse_byte_range"]
