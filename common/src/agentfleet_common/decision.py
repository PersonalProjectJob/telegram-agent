"""Guidance for the Community agents, as Markdown files written in Bot Hub: who does what, and what pictures look like."""
import json
import os
from pathlib import Path
import tempfile

DEFAULT = Path(__file__).with_name("decision.md")
IMAGES = Path(__file__).with_name("image-style.md")
LONGEST = 8000


def load(folder: Path, default: Path) -> dict:
    """The owner's version of a guidance file, or the default while there is none."""
    try:
        text = (Path(folder) / default.name).read_text("utf-8").strip()[:LONGEST]
    except (OSError, ValueError):
        text = ""
    return dict(text=text or default.read_text("utf-8").strip(), custom=bool(text))


def store(folder: Path, default: Path, text: object) -> None:
    text = text.replace("\r\n", "\n").strip() if isinstance(text, str) else ""
    if not text or len(text) > LONGEST or "\0" in text:
        raise ValueError(f"Nội dung hướng dẫn cần từ 1 đến {LONGEST} ký tự.")
    if text == default.read_text("utf-8").strip():
        (Path(folder) / default.name).unlink(missing_ok=True)  # follows later versions of the default
    else:
        _write(Path(folder) / default.name, text + "\n")


def read(folder: Path) -> dict:
    """`enabled` False: the code deals out the posts, as before there was a decision agent."""
    folder = Path(folder)
    try:
        enabled = json.loads((folder / "decision.json").read_text("utf-8")).get("enabled") is True
    except (OSError, ValueError, AttributeError):
        enabled = False
    return dict(load(folder, DEFAULT), enabled=enabled)


def _write(path: Path, text: str) -> None:
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".decision-")  # created 0600
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
            out.write(text)
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise


def save(folder: Path, text: object, enabled: object) -> dict:
    folder = Path(folder)
    if not isinstance(enabled, bool):
        raise ValueError("Chưa chọn bật hay tắt Agent điều phối.")
    store(folder, DEFAULT, text)
    _write(folder / "decision.json", json.dumps({"enabled": enabled}) + "\n")
    return read(folder)
