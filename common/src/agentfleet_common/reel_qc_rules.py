"""Dedicated Markdown rulebook (`reel-qc.md`) for Reel video quality standards & Agent QC.

Kept separate from `decision.md` (general coordination) so Admin can optimize and track video
quality criteria independently in Bot Hub, and embed them into both video prompting and QC.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

DEFAULT = Path(__file__).with_name("reel-qc.md")
FILENAME = "reel-qc.md"
LONGEST = 8000


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".reel-qc-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
            out.write(text)
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def read(folder: Path) -> dict:
    folder = Path(folder)
    default_text = DEFAULT.read_text("utf-8").strip()
    try:
        custom_text = (folder / FILENAME).read_text("utf-8").strip()[:LONGEST]
    except (OSError, ValueError):
        custom_text = ""
    return {
        "text": custom_text or default_text,
        "custom": bool(custom_text),
        "longest": LONGEST,
        "default": default_text,
    }


def save(folder: Path, text: object) -> dict:
    folder = Path(folder)
    text_str = text.replace("\r\n", "\n").strip() if isinstance(text, str) else ""
    if not text_str or len(text_str) > LONGEST or "\0" in text_str:
        raise ValueError(f"Nội dung tiêu chí kiểm duyệt Reel cần từ 1 đến {LONGEST} ký tự.")
    default_text = DEFAULT.read_text("utf-8").strip()
    target = folder / FILENAME
    if text_str == default_text:
        target.unlink(missing_ok=True)
    else:
        _write(target, text_str + "\n")
    return read(folder)
