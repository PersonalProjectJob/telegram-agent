"""MP4 validation, lossless Veo pass-through, optional FFmpeg subtitle/hook burn, and poster extraction."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import textwrap
from pathlib import Path

from agentfleet_common.reels_store import MAX_VIDEO_BYTES

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
)


class ReelMediaError(RuntimeError):
    """Raised when generated video bytes fail format or post-processing checks."""


def validate_mp4_header(path: Path) -> bool:
    """Pure-Python check for non-empty ISO BMFF MP4 signature (`ftyp`) within MAX_VIDEO_BYTES."""
    target = Path(path)
    if target.is_symlink() or not target.is_file():
        return False
    size = target.stat().st_size
    if size < 16 or size > MAX_VIDEO_BYTES:
        return False
    with target.open("rb") as handle:
        header = handle.read(16)
    return header[4:8] == b"ftyp"


def find_unicode_font(preferred: str | None = None) -> str | None:
    if preferred and Path(preferred).is_file():
        return str(Path(preferred))
    for candidate in FONT_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    return None


# Backwards-compatible alias
find_vietnamese_font = find_unicode_font


def _escape_filter_path(path: Path) -> str:
    """Escape file paths for FFmpeg filter options (Windows drive colons and quotes)."""
    value = path.resolve().as_posix()
    value = value.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    return value


def _srt_timestamp(seconds: float) -> str:
    ms_total = max(0, int(round(float(seconds) * 1000)))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def write_srt(subtitles: list[dict], srt_path: Path) -> Path | None:
    """Write validated timed subtitle cues as UTF-8 SRT for multi-language FFmpeg burning."""
    lines: list[str] = []
    idx = 0
    for cue in subtitles or []:
        if not isinstance(cue, dict):
            continue
        text = " ".join(str(cue.get("text") or "").split()).strip()
        if not text:
            continue
        try:
            start = max(0.0, float(cue.get("start", 0.0)))
            end = max(start + 0.4, float(cue.get("end", start + 2.5)))
        except (TypeError, ValueError):
            continue
        idx += 1
        wrapped = "\n".join(textwrap.wrap(text, width=32)[:2])
        lines.append(f"{idx}\n{_srt_timestamp(start)} --> {_srt_timestamp(end)}\n{wrapped}\n")
    if not lines:
        return None
    srt_path.parent.mkdir(parents=True, exist_ok=True)
    srt_path.write_text("\n".join(lines), encoding="utf-8")
    return srt_path


def probe_video(path: Path, *, ffprobe_bin: str | None = None) -> dict:
    """Probe dimensions, codecs, and duration with ffprobe if available."""
    binary = ffprobe_bin if ffprobe_bin is not None else shutil.which("ffprobe")
    if not binary:
        return {"probed": False}
    cmd = [
        binary,
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
    if proc.returncode != 0:
        return {"probed": False, "error": proc.stderr.strip()[:200]}
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        return {"probed": False}
    streams = data.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    width = int(v_stream.get("width") or 0)
    height = int(v_stream.get("height") or 0)
    raw_duration = (data.get("format") or {}).get("duration") or v_stream.get("duration") or 0
    try:
        duration = round(float(raw_duration), 2)
    except (TypeError, ValueError):
        duration = 0.0
    return {
        "probed": True,
        "width": width,
        "height": height,
        "is_vertical": height > width > 0,
        "duration_sec": duration,
        "video_codec": str(v_stream.get("codec_name") or ""),
        "audio_codec": str(a_stream.get("codec_name") or "") if a_stream else "",
        "has_audio": a_stream is not None,
    }


def build_ffmpeg_command(
    ffmpeg_bin: str,
    raw_video: Path,
    out_video: Path,
    *,
    textfile: Path | None = None,
    font_file: str | None = None,
    srt_file: Path | None = None,
) -> list[str]:
    """Build FFmpeg command for 9:16 H.264/AAC MP4 with optional safe-zone hook and UTF-8 SRT subtitles."""
    filters = [
        "scale=720:1280:force_original_aspect_ratio=increase",
        "crop=720:1280",
        "setsar=1",
    ]
    if textfile is not None and font_file:
        font_opt = _escape_filter_path(Path(font_file))
        txt_opt = _escape_filter_path(textfile)
        filters.append(
            f"drawtext=fontfile='{font_opt}':textfile='{txt_opt}'"
            ":fontcolor=white:fontsize=34:line_spacing=10"
            ":box=1:boxcolor=black@0.55:boxborderw=18"
            ":x=(w-text_w)/2:y=h*0.14"
        )
    if srt_file is not None:
        srt_opt = _escape_filter_path(srt_file)
        # Bottom-center inside mobile Reel safe zone (MarginV=120 keeps clear of caption/CTA overlay).
        filters.append(
            f"subtitles='{srt_opt}':charenc=UTF-8"
            ":force_style='Alignment=2,MarginV=120,Fontsize=18,PrimaryColour=&H00FFFFFF,"
            "OutlineColour=&H80000000,BorderStyle=3,Outline=2,Shadow=0'"
        )
    return [
        ffmpeg_bin,
        "-y",
        "-i", str(raw_video),
        "-vf", ",".join(filters),
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "22",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        "-movflags", "+faststart",
        str(out_video),
    ]


def build_poster_command(ffmpeg_bin: str, video_path: Path, poster_path: Path) -> list[str]:
    return [
        ffmpeg_bin,
        "-y",
        "-ss", "0.5",
        "-i", str(video_path),
        "-vframes", "1",
        "-vf", "scale=480:-2",
        "-q:v", "4",
        str(poster_path),
    ]


def _extract_poster(ffmpeg: str, video_path: Path, poster_path: Path) -> Path | None:
    p_cmd = build_poster_command(ffmpeg, video_path, poster_path)
    p_proc = subprocess.run(p_cmd, capture_output=True, text=True, timeout=30, check=False)
    if p_proc.returncode == 0 and poster_path.is_file() and poster_path.stat().st_size > 0:
        return poster_path
    poster_path.unlink(missing_ok=True)
    return None


def postprocess_reel(
    raw_video: Path,
    out_dir: Path,
    *,
    hook_text: str = "",
    subtitles: list[dict] | None = None,
    burn_overlay: bool = False,
    fallback_duration: float = 8.0,
    font_file: str | None = None,
    ffmpeg_bin: str | None = None,
    ffprobe_bin: str | None = None,
) -> dict:
    """Validate MP4, preserve original Google Veo quality by default, and optionally burn overlay/subtitles.

    - When no overlay/subtitle burn is needed (or ffmpeg is unavailable), keeps the original MP4
      byte-for-byte (zero re-encode quality loss!) and only uses ffmpeg (if installed) to extract `poster.jpg`.
    - When `burn_overlay=True` (or timed `subtitles` + `ffmpeg` are provided with burning enabled),
      renders crisp UTF-8 multi-language subtitles/hook in the 9:16 mobile safe zone.
    """
    src = Path(raw_video)
    if not validate_mp4_header(src):
        raise ReelMediaError("Tệp video đầu vào không phải định dạng MP4 hợp lệ hoặc vượt giới hạn dung lượng.")

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    final_video = out_dir / "video.mp4"
    poster_path = out_dir / "poster.jpg"

    ffmpeg = ffmpeg_bin if ffmpeg_bin is not None else shutil.which("ffmpeg")
    has_hook = bool(hook_text.strip())
    has_subs = bool(subtitles)
    should_reencode = bool(ffmpeg and burn_overlay and (has_hook or has_subs))

    if not should_reencode:
        # Preserve original Veo MP4 byte-for-byte (100% original quality, no generational loss).
        shutil.copy2(src, final_video)
        extracted_poster = _extract_poster(ffmpeg, final_video, poster_path) if ffmpeg else None
        info = probe_video(final_video, ffprobe_bin=ffprobe_bin)
        duration = info.get("duration_sec") or float(fallback_duration)
        return {
            "video_path": final_video,
            "poster_path": extracted_poster,
            "duration_sec": float(duration),
            "postprocessed": False,
            "overlay_applied": False,
            "subtitles_burned": False,
            "probe": info,
        }

    textfile: Path | None = None
    srt_file: Path | None = None
    chosen_font = find_unicode_font(font_file) if has_hook else None
    if has_hook and chosen_font:
        wrapped = "\n".join(textwrap.wrap(" ".join(hook_text.split()), width=28)[:3])
        textfile = out_dir / ".hook.txt"
        textfile.write_text(wrapped, encoding="utf-8")
    if has_subs:
        srt_file = write_srt(subtitles or [], out_dir / ".subtitles.srt")

    try:
        cmd = build_ffmpeg_command(
            ffmpeg, src, final_video, textfile=textfile, font_file=chosen_font, srt_file=srt_file
        )
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
        if proc.returncode != 0 or not validate_mp4_header(final_video):
            raise ReelMediaError(f"FFmpeg xử lý phụ đề/chuẩn hóa video thất bại: {proc.stderr.strip()[:220]}")
    finally:
        for temp_file in (textfile, srt_file):
            if temp_file is not None:
                try:
                    os.unlink(temp_file)
                except OSError:
                    pass

    extracted_poster = _extract_poster(ffmpeg, final_video, poster_path)
    info = probe_video(final_video, ffprobe_bin=ffprobe_bin)
    duration = info.get("duration_sec") or float(fallback_duration)
    return {
        "video_path": final_video,
        "poster_path": extracted_poster,
        "duration_sec": float(duration),
        "postprocessed": True,
        "overlay_applied": bool(textfile and chosen_font),
        "subtitles_burned": bool(srt_file),
        "probe": info,
    }
