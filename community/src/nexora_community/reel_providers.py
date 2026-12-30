"""VideoProvider adapter layer for Nexora Community Reels (Google Veo primary + Mock + extensible slots).

Design goals:
- Pure Python stdlib (`http.client`, `json`, `base64`, `urllib.parse`, `pathlib`).
- Strict host allowlist for both API calls and generated video downloads (prevents SSRF / key leakage).
- Monthly USD budget reservation/tracking per provider so video generation never exceeds the configured cap.
- Injectable HTTP/sleep hooks for deterministic offline unit tests.
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from agentfleet_common.reels_store import MAX_VIDEO_BYTES

VN = timezone(timedelta(hours=7))
KEYS_DIR = Path.home() / ".config" / "bot-agents"
VIDEO_SPEND_DB = KEYS_DIR / "video-spend.sqlite3"
DEFAULT_MONTHLY_CAP_USD = 20.0
DEFAULT_VEO_MODEL = "veo-3.1-fast-generate-001"

GEMINI_API_HOST = "generativelanguage.googleapis.com"
ALLOWED_DOWNLOAD_HOSTS = frozenset({
    "generativelanguage.googleapis.com",
    "storage.googleapis.com",
})

# Conservative USD/second estimates for Veo 3.1 tiers (720p/1080p with audio).
VEO_USD_PER_SECOND = {
    "lite": 0.08,
    "fast": 0.12,
    "standard": 0.40,
}

MODEL_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
OPERATION_RE = re.compile(r"^[A-Za-z0-9/_.-]{4,240}$")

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
    generate_audio: bool = True


@dataclass(frozen=True)
class VideoResult:
    video_path: Path
    duration_sec: float
    provider: str
    model: str
    estimated_usd: float | None
    operation_name: str = ""


def veo_rate_per_second(model: str) -> float:
    low = (model or "").lower()
    if "lite" in low:
        return VEO_USD_PER_SECOND["lite"]
    if "fast" in low:
        return VEO_USD_PER_SECOND["fast"]
    return VEO_USD_PER_SECOND["standard"]


def estimate_veo_cost(model: str, duration_sec: int) -> float:
    secs = max(1, min(int(duration_sec), 60))
    return round(veo_rate_per_second(model) * secs, 4)


def _month_start_ts(now_ts: float | None = None) -> float:
    ts = time.time() if now_ts is None else now_ts
    dt = datetime.fromtimestamp(ts, VN).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return dt.timestamp()


class VideoBudgetLedger:
    """Lightweight monthly USD cap guard for video API calls (reserves before calling, settles after)."""

    def __init__(self, db_path: Path = VIDEO_SPEND_DB, default_cap: float = DEFAULT_MONTHLY_CAP_USD) -> None:
        self.db_path = Path(db_path)
        self.default_cap = float(default_cap)

    def _open(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=10.0, isolation_level=None)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS limits (provider TEXT PRIMARY KEY, cap_usd REAL NOT NULL)"
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS video_calls (
                id TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                at REAL NOT NULL,
                usd REAL NOT NULL,
                settled INTEGER NOT NULL DEFAULT 0
            )"""
        )
        try:
            os.chmod(self.db_path, 0o600)
        except OSError:
            pass
        return conn

    def set_cap(self, provider: str, cap_usd: float) -> None:
        if cap_usd < 0 or cap_usd > 10_000:
            raise ValueError("cap_usd out of range")
        with closing(self._open()) as db:
            db.execute("INSERT OR REPLACE INTO limits VALUES (?, ?)", (provider, float(cap_usd)))

    def month_used(self, provider: str, now_ts: float | None = None) -> tuple[float, float]:
        with closing(self._open()) as db:
            row = db.execute("SELECT cap_usd FROM limits WHERE provider=?", (provider,)).fetchone()
            cap = float(row[0]) if row else self.default_cap
            used_row = db.execute(
                "SELECT COALESCE(SUM(usd), 0.0) FROM video_calls WHERE provider=? AND at>=?",
                (provider, _month_start_ts(now_ts)),
            ).fetchone()
            return round(float(used_row[0]), 4), cap

    def reserve(self, provider: str, model: str, estimated_usd: float, now_ts: float | None = None) -> str:
        ts = time.time() if now_ts is None else now_ts
        with closing(self._open()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute("SELECT cap_usd FROM limits WHERE provider=?", (provider,)).fetchone()
                cap = float(row[0]) if row else self.default_cap
                used_row = db.execute(
                    "SELECT COALESCE(SUM(usd), 0.0) FROM video_calls WHERE provider=? AND at>=?",
                    (provider, _month_start_ts(ts)),
                ).fetchone()
                used = float(used_row[0])
                if used + estimated_usd > cap + 1e-9:
                    db.execute("ROLLBACK")
                    raise VideoProviderError(
                        "cap",
                        f"Đã chạm trần chi phí video tháng ({used:.2f}/{cap:.2f} USD cho {provider}).",
                    )
                call_id = uuid.uuid4().hex
                db.execute(
                    "INSERT INTO video_calls (id, provider, model, at, usd, settled) VALUES (?, ?, ?, ?, ?, 0)",
                    (call_id, provider, model, ts, float(estimated_usd)),
                )
                db.execute("COMMIT")
                return call_id
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def settle(self, call_id: str, actual_usd: float | None) -> None:
        with closing(self._open()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                usd = 0.0 if actual_usd is None else float(actual_usd)
                db.execute("UPDATE video_calls SET usd=?, settled=1 WHERE id=?", (usd, call_id))
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise


def load_gemini_video_config(keys_dir: Path = KEYS_DIR) -> tuple[str, str]:
    """Load Gemini API key and optional Veo model override without exposing secrets to logs."""
    model = os.environ.get("NEXORA_VEO_MODEL", "").strip() or DEFAULT_VEO_MODEL
    key = ""
    for filename in ("video-provider.json", "gemini.json"):
        path = Path(keys_dir) / filename
        if not path.is_file() or path.is_symlink():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        if filename == "video-provider.json":
            veo_cfg = data.get("veo") if isinstance(data.get("veo"), dict) else data
            if isinstance(veo_cfg.get("model"), str) and MODEL_ID_RE.fullmatch(veo_cfg["model"].strip()):
                model = veo_cfg["model"].strip()
            if isinstance(veo_cfg.get("key"), str) and veo_cfg["key"].strip():
                key = veo_cfg["key"].strip()
                break
        elif isinstance(data.get("key"), str) and data["key"].strip():
            key = data["key"].strip()
            break
    if not key:
        key = os.environ.get("GEMINI_API_KEY", "").strip() or os.environ.get("GOOGLE_API_KEY", "").strip()
    return key, model


def _default_https_request(
    host: str,
    method: str,
    path: str,
    headers: dict[str, str],
    body: bytes | None = None,
    timeout: int = 60,
    max_bytes: int = 20 * 1024 * 1024,
) -> tuple[int, dict[str, str], bytes]:
    if host not in ALLOWED_DOWNLOAD_HOSTS:
        raise VideoProviderError("provider_error", f"Host không nằm trong danh sách cho phép: {host}")
    conn = http.client.HTTPSConnection(host, timeout=timeout)
    try:
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        raw = resp.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise VideoProviderError("provider_error", "Phản hồi video vượt quá giới hạn dung lượng cho phép.")
        return resp.status, resp_headers, raw
    except (OSError, http.client.HTTPException) as exc:
        raise VideoProviderError("provider_error", f"Lỗi kết nối tới {host}: {type(exc).__name__}") from None
    finally:
        conn.close()


def _classify_http_error(status: int, raw: bytes) -> VideoProviderError:
    low = raw[:2000].decode("utf-8", errors="replace").lower()
    if status in (401, 403) or (status == 400 and "api_key_invalid" in low):
        return VideoProviderError("auth", "Khóa Gemini API bị từ chối hoặc không có quyền gọi Veo.")
    if status in (402, 429) or "quota" in low or "resource_exhausted" in low:
        return VideoProviderError("quota", "Tài khoản Gemini/Veo đã hết hạn mức hoặc bị giới hạn tốc độ.")
    if status == 504:
        return VideoProviderError("timeout", "Máy chủ tạo video phản hồi quá thời gian chờ.")
    return VideoProviderError("provider_error", f"Gemini Veo API trả về HTTP {status}.")


class VideoProvider:
    provider_id: str = ""

    def generate(self, request: VideoRequest, out_dir: Path, stop: threading.Event) -> VideoResult:
        raise NotImplementedError


class GoogleVeoProvider(VideoProvider):
    """Google Veo REST API (`:predictLongRunning` + operation polling + safe video download)."""

    provider_id = "veo"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        keys_dir: Path = KEYS_DIR,
        budget: VideoBudgetLedger | None = None,
        poll_interval_sec: float = 5.0,
        timeout_sec: float = 240.0,
        http_request: Callable[..., tuple[int, dict[str, str], bytes]] = _default_https_request,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        loaded_key, loaded_model = load_gemini_video_config(keys_dir)
        self.api_key = (api_key if api_key is not None else loaded_key).strip()
        self.model = (model if model is not None else loaded_model).strip()
        self.budget = budget if budget is not None else VideoBudgetLedger()
        self.poll_interval_sec = max(0.05, float(poll_interval_sec))
        self.timeout_sec = max(5.0, float(timeout_sec))
        self._http = http_request
        self._sleep = sleep_fn

    def _extract_video_payload(self, operation_data: dict) -> tuple[str | None, bytes | None]:
        response = operation_data.get("response")
        if not isinstance(response, dict):
            return None, None
        # Shape 1: generateVideoResponse.generatedSamples[].video.{uri,bytesBase64Encoded}
        gvr = response.get("generateVideoResponse")
        if isinstance(gvr, dict):
            filtered = gvr.get("raiMediaFilteredReasons")
            if filtered:
                raise VideoProviderError("safety_blocked", f"Veo chặn nội dung do bộ lọc an toàn: {filtered[0]}")
            samples = gvr.get("generatedSamples")
            if isinstance(samples, list) and samples:
                video = samples[0].get("video") if isinstance(samples[0], dict) else None
                if isinstance(video, dict):
                    return self._parse_video_obj(video)
        # Shape 2: generatedVideos[].video.{uri,bytesBase64Encoded}
        videos = response.get("generatedVideos")
        if isinstance(videos, list) and videos:
            video = videos[0].get("video") if isinstance(videos[0], dict) else None
            if isinstance(video, dict):
                return self._parse_video_obj(video)
        return None, None

    @staticmethod
    def _parse_video_obj(video: dict) -> tuple[str | None, bytes | None]:
        b64 = video.get("bytesBase64Encoded")
        if isinstance(b64, str) and b64:
            try:
                return None, base64.b64decode(b64, validate=True)
            except ValueError as exc:
                raise VideoProviderError("provider_error", f"Dữ liệu base64 video không hợp lệ: {exc}") from None
        uri = video.get("uri")
        if isinstance(uri, str) and uri.strip():
            return uri.strip(), None
        return None, None

    def _download_uri(self, uri: str) -> bytes:
        current = uri
        for _ in range(3):  # Follow at most 2 safe redirects within ALLOWED_DOWNLOAD_HOSTS
            parsed = urlsplit(current)
            if parsed.scheme != "https" or (parsed.hostname or "").lower() not in ALLOWED_DOWNLOAD_HOSTS:
                raise VideoProviderError("provider_error", "Đường dẫn tải video không thuộc tên miền Google được phép.")
            path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
            headers = {"x-goog-api-key": self.api_key} if (parsed.hostname or "").lower() == GEMINI_API_HOST else {}
            status, resp_headers, raw = self._http(
                parsed.hostname.lower(), "GET", path, headers, None, 90, MAX_VIDEO_BYTES
            )
            if status in (301, 302, 303, 307, 308) and resp_headers.get("location"):
                current = resp_headers["location"]
                continue
            if status != 200:
                raise _classify_http_error(status, raw)
            if not raw:
                raise VideoProviderError("provider_error", "Tệp video tải từ Veo bị rỗng.")
            return raw
        raise VideoProviderError("provider_error", "Quá số lần chuyển hướng khi tải video từ Veo.")

    def generate(self, request: VideoRequest, out_dir: Path, stop: threading.Event) -> VideoResult:
        if not self.api_key:
            raise VideoProviderError("auth", "Chưa cấu hình khóa Gemini API cho Google Veo.")
        if not MODEL_ID_RE.fullmatch(self.model):
            raise VideoProviderError("provider_error", f"Tên model Veo không hợp lệ: {self.model}")
        if stop.is_set():
            raise VideoProviderError("timeout", "Đã dừng theo yêu cầu trước khi gọi Veo.")

        duration = max(4, min(int(request.duration_sec), 8))
        estimated = estimate_veo_cost(self.model, duration)
        call_id = self.budget.reserve(self.provider_id, self.model, estimated)

        parameters: dict[str, object] = {
            "aspectRatio": request.aspect_ratio or "9:16",
            "resolution": request.resolution or "720p",
            "durationSeconds": duration,
            "sampleCount": 1,
        }
        if request.negative_prompt.strip():
            parameters["negativePrompt"] = request.negative_prompt.strip()[:500]
        payload = json.dumps(
            {"instances": [{"prompt": request.prompt.strip()}], "parameters": parameters},
            ensure_ascii=False,
        ).encode("utf-8")

        settled = False
        try:
            status, _, raw = self._http(
                GEMINI_API_HOST,
                "POST",
                f"/v1beta/models/{self.model}:predictLongRunning",
                {"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                payload,
                60,
                2 * 1024 * 1024,
            )
            if status != 200:
                if status != 504:
                    self.budget.settle(call_id, None)
                    settled = True
                raise _classify_http_error(status, raw)

            op_data = json.loads(raw.decode("utf-8"))
            op_name = op_data.get("name") if isinstance(op_data, dict) else None
            if not isinstance(op_name, str) or not OPERATION_RE.fullmatch(op_name):
                raise VideoProviderError("provider_error", "Veo không trả về mã operation hợp lệ.")

            deadline = time.monotonic() + self.timeout_sec
            while not op_data.get("done"):
                if stop.is_set():
                    raise VideoProviderError("timeout", "Đã dừng trong lúc chờ Veo hoàn tất video.")
                if time.monotonic() >= deadline:
                    raise VideoProviderError("timeout", "Quá thời gian chờ Google Veo tạo video.")
                self._sleep(self.poll_interval_sec)
                poll_path = f"/v1beta/{op_name.lstrip('/')}"
                p_status, _, p_raw = self._http(
                    GEMINI_API_HOST,
                    "GET",
                    poll_path,
                    {"x-goog-api-key": self.api_key},
                    None,
                    30,
                    MAX_VIDEO_BYTES,
                )
                if p_status != 200:
                    raise _classify_http_error(p_status, p_raw)
                op_data = json.loads(p_raw.decode("utf-8"))

            if isinstance(op_data.get("error"), dict):
                err_msg = str(op_data["error"].get("message") or "Veo trả về lỗi")
                self.budget.settle(call_id, None)
                settled = True
                raise VideoProviderError("provider_error", err_msg[:300])

            uri, inline_bytes = self._extract_video_payload(op_data)
            video_bytes = inline_bytes if inline_bytes is not None else (self._download_uri(uri) if uri else None)
            if not video_bytes:
                raise VideoProviderError("provider_error", "Veo hoàn tất nhưng không có dữ liệu video trong phản hồi.")

            out_dir = Path(out_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            out_path = out_dir / "veo-raw.mp4"
            out_path.write_bytes(video_bytes)
            self.budget.settle(call_id, estimated)
            settled = True
            return VideoResult(
                video_path=out_path,
                duration_sec=float(duration),
                provider=self.provider_id,
                model=self.model,
                estimated_usd=estimated,
                operation_name=op_name,
            )
        except VideoProviderError:
            raise
        except (ValueError, KeyError, TypeError, OSError) as exc:
            if not settled:
                self.budget.settle(call_id, None)
            raise VideoProviderError("provider_error", f"Lỗi xử lý phản hồi Veo: {type(exc).__name__}") from None


class MockVideoProvider(VideoProvider):
    """Offline deterministic video generator for dry-runs, demos, and automated tests."""

    provider_id = "mock"

    def __init__(self, *, model: str = "mock-veo-9x16", use_ffmpeg: bool = True) -> None:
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
    if key == "veo":
        return GoogleVeoProvider(**kwargs)
    if key == "mock":
        return MockVideoProvider(**kwargs)
    if key in ("kling", "seedance"):
        raise VideoProviderError(
            "not_configured",
            f"Adapter '{key}' đã có slot kiến trúc nhưng chưa kích hoạt ở giai đoạn này (hiện dùng 'veo' hoặc 'mock').",
        )
    raise VideoProviderError("not_configured", f"Provider video không hỗ trợ: {name}")
