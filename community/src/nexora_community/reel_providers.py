"""Video makers behind one interface: Gemini Omni Flash (paid) and an offline mock.

A paid video is held under the monthly cap of the Gemini key (agentfleet_common.spend), together with every other
call of that key. Google shut Veo down in the Gemini API on 2026-10-22; Omni Flash is its named replacement.
"""

from __future__ import annotations

import base64
import http.client
import json
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from agentfleet_common import paid, spend
from agentfleet_common.reels_store import MAX_VIDEO_BYTES

HOST = paid.HOSTS["gemini"]
MODEL = "gemini-omni-1.2-flash"
MAKING = 300  # seconds Google may take for one video
FILE_RE = re.compile(r"/v1beta/files/([A-Za-z0-9_-]{1,80}):download")

# Minimal valid ISO BMFF ftyp header + free box for stub mode when ffmpeg is absent.
MINIMAL_MP4_STUB = (
    b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
    b"\x00\x00\x00\x08free"
)


class VideoProviderError(RuntimeError):
    """Structured video generation failure."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class VideoRequest:
    prompt: str
    duration_sec: int = 8
    aspect_ratio: str = "9:16"
    resolution: str = "720p"
    negative_prompt: str = ""


@dataclass(frozen=True)
class VideoResult:
    video_path: Path
    duration_sec: float
    provider: str
    model: str
    estimated_usd: float | None
    usage: dict = field(default_factory=dict)  # tokens, for the cost page


PROBLEMS = {
    "auth": "Khóa Gemini API bị từ chối hoặc không có quyền tạo video.",
    "quota": "Khóa Gemini đã hết hạn mức hoặc bị giới hạn tốc độ.",
    "timeout": "Google không trả lời trong thời gian chờ.",
    "busy": "Máy chủ của Google đang quá tải.",
    "cli_failure": "Google từ chối yêu cầu tạo video.",
}


class VideoProvider:
    provider_id: str = ""

    def generate(self, request: VideoRequest, out_dir: Path, stop: threading.Event) -> VideoResult:
        raise NotImplementedError


class OmniVideoProvider(VideoProvider):
    """Gemini Omni Flash through the Interactions API."""

    provider_id = "omni"

    def __init__(self, *, poll_sec: float = 3.0) -> None:
        self.poll_sec = poll_sec

    @staticmethod
    def _key() -> str:
        try:
            return json.loads((paid.KEYS / "gemini.json").read_text("ascii"))["key"]
        except (OSError, ValueError, KeyError, TypeError):
            raise VideoProviderError("auth", "Chưa kết nối Gemini API Key ở AI & Provider.") from None

    @staticmethod
    def _get(path: str, key: str, limit: int) -> bytes:
        connection = http.client.HTTPSConnection(HOST, timeout=90)
        try:
            connection.request("GET", path, headers={"x-goog-api-key": key})
            response = connection.getresponse()
            raw = response.read(limit + 1)
        finally:
            connection.close()
        if response.status != 200 or len(raw) > limit:
            raise VideoProviderError("provider_error", f"Không tải được video từ Google (HTTP {response.status}).")
        return raw

    def _fetch(self, uri: str, key: str) -> bytes:
        """The key goes to Google's API host only, and the path is rebuilt from the file name."""
        parts = urlsplit(uri)
        found = FILE_RE.fullmatch(parts.path)
        if parts.scheme != "https" or parts.hostname != HOST or not found:
            raise VideoProviderError("provider_error", "Đường dẫn tải video không thuộc Google.")
        deadline = time.monotonic() + 120
        while True:
            state = json.loads(self._get(f"/v1beta/files/{found[1]}", key, 100_000)).get("state")
            if state == "ACTIVE":
                return self._get(f"/v1beta/files/{found[1]}:download?alt=media", key, MAX_VIDEO_BYTES)
            if state == "FAILED" or time.monotonic() > deadline:
                raise VideoProviderError("provider_error", "Google không xử lý xong tệp video.")
            time.sleep(self.poll_sec)

    def _ask(self, body: bytes, seconds: int, key: str) -> tuple[dict, float | None]:
        """The finished interaction and what it cost. The cost is on the ledger whatever happens to the video later."""
        connection = http.client.HTTPSConnection(HOST, timeout=MAKING)
        try:
            connection.connect()  # before anything is set aside: a network that is down costs nothing
            call = spend.reserve_video(MODEL, len(body), seconds)
            connection.request("POST", "/v1beta/interactions", body,
                               {"x-goog-api-key": key, "Content-Type": "application/json"})
            response = connection.getresponse()
            raw = response.read(2 * MAX_VIDEO_BYTES)
        finally:
            connection.close()
        if response.status != 200:
            if response.status != 504:  # after a time-out nobody knows what was charged
                spend.settle_video(call, 0)
            raise VideoProviderError(code := paid.failure(response.status, raw), f"{PROBLEMS[code]} (HTTP {response.status})")
        data = json.loads(raw)
        usage = data.get("usage") or {}
        by_kind = {row["modality"].lower(): row["tokens"] for row in usage.get("output_tokens_by_modality") or []}
        if "video" not in by_kind:  # not told apart: the highest cost stays on the ledger
            return data, None
        text = (usage.get("total_output_tokens") or 0) - by_kind["video"] + (usage.get("total_thought_tokens") or 0)
        usd = spend.video_cost(MODEL, usage.get("total_input_tokens") or 0, max(text, 0), by_kind["video"])
        spend.settle_video(call, usd)
        return data, usd

    def generate(self, request: VideoRequest, out_dir: Path, stop: threading.Event) -> VideoResult:
        if stop.is_set():
            raise VideoProviderError("timeout", "Đã dừng theo yêu cầu trước khi tạo video.")
        key = self._key()
        seconds = max(4, min(int(request.duration_sec), 8))
        prompt = request.prompt.strip()
        if request.negative_prompt.strip():  # it has no field of its own in this API
            prompt += f"\nDo not include: {request.negative_prompt.strip()[:500]}."
        body = json.dumps({"model": MODEL, "input": prompt, "response_format": {
            "type": "video", "aspect_ratio": request.aspect_ratio, "resolution": request.resolution,
            "duration": f"{seconds}s", "delivery": "uri"}}, ensure_ascii=False).encode("utf-8")
        try:
            data, usd = self._ask(body, seconds, key)
            videos = [part for step in data.get("steps") or [] if step.get("type") == "model_output"
                      for part in step.get("content") or [] if part.get("type") == "video"]
            if not videos:
                raise VideoProviderError("safety_blocked", f"Google không trả về video (trạng thái: {data.get('status')}), "
                                         "thường do bộ lọc an toàn. Hãy sửa yêu cầu của chủ đề.")
            video = videos[0]
            raw = base64.b64decode(video["data"]) if video.get("data") else self._fetch(video["uri"], key)
        except spend.Capped:
            raise VideoProviderError("cap", "Đã chạm trần chi phí tháng của khóa Gemini nên chưa tạo video.") from None
        except TimeoutError:
            raise VideoProviderError("timeout", PROBLEMS["timeout"]) from None
        except (OSError, http.client.HTTPException, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError) as error:
            raise VideoProviderError("provider_error", f"Lỗi khi tạo video: {type(error).__name__}") from None
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "omni-raw.mp4"
        path.write_bytes(raw)
        usage = data.get("usage") or {}
        return VideoResult(video_path=path, duration_sec=float(seconds), provider=self.provider_id, model=MODEL, estimated_usd=usd,
                           usage={"input_tokens": usage.get("total_input_tokens"),
                                  "output_tokens": (usage.get("total_output_tokens") or 0) + (usage.get("total_thought_tokens") or 0)})


class MockVideoProvider(VideoProvider):
    """Offline deterministic video generator for dry-runs, demos, and automated tests."""

    provider_id = "mock"

    def __init__(self, *, model: str = "mock-9x16", use_ffmpeg: bool = True) -> None:
        self.model = model
        self.use_ffmpeg = use_ffmpeg

    def generate(self, request: VideoRequest, out_dir: Path, stop: threading.Event) -> VideoResult:
        if stop.is_set():
            raise VideoProviderError("timeout", "Đã dừng trước khi tạo video mẫu.")
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / "mock-raw.mp4"
        duration = max(4, min(int(request.duration_sec), 15))
        ffmpeg = shutil.which("ffmpeg") if self.use_ffmpeg else None
        if ffmpeg:
            cmd = [
                ffmpeg,
                "-y",
                "-f", "lavfi",
                "-i", f"color=c=#1f2937:s=720x1280:d={duration}:r=24",
                "-f", "lavfi",
                "-i", f"anullsrc=r=44100:cl=stereo:d={duration}",
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                "-shortest",
                "-movflags", "+faststart",
                str(out_path),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45, check=False)
            if proc.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 0:
                return VideoResult(
                    video_path=out_path,
                    duration_sec=float(duration),
                    provider=self.provider_id,
                    model=self.model,
                    estimated_usd=0.0,
                )
        out_path.write_bytes(MINIMAL_MP4_STUB)
        return VideoResult(
            video_path=out_path,
            duration_sec=float(duration),
            provider=self.provider_id,
            model=self.model,
            estimated_usd=0.0,
        )


def get_provider(name: str, **kwargs) -> VideoProvider:
    key = (name or "").strip().lower()
    if key == "omni":
        return OmniVideoProvider(**kwargs)
    if key == "mock":
        return MockVideoProvider(**kwargs)
    if key in ("kling", "seedance"):
        raise VideoProviderError(
            "not_configured",
            f"Adapter '{key}' đã có slot kiến trúc nhưng chưa kích hoạt ở giai đoạn này (hiện dùng 'omni' hoặc 'mock').",
        )
    raise VideoProviderError("not_configured", f"Provider video không hỗ trợ: {name}")
