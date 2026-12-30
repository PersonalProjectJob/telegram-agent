"""The guidance of the agent that decides what each Community persona does: a Markdown file written in Bot Hub."""
import json
import os
from pathlib import Path
import tempfile

DEFAULT = Path(__file__).with_name("decision.md")
LONGEST = 8000


def read(folder: Path) -> dict:
    """`enabled` False: the code deals out the posts, as before there was a decision agent."""
    folder = Path(folder)
    try:
        enabled = json.loads((folder / "decision.json").read_text("utf-8")).get("enabled") is True
    except (OSError, ValueError, AttributeError):
        enabled = False
    try:
        text = (folder / "decision.md").read_text("utf-8").strip()[:LONGEST]
    except (OSError, ValueError):
        text = ""
    return dict(enabled=enabled, text=text or DEFAULT.read_text("utf-8").strip(), custom=bool(text))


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
    text = text.replace("\r\n", "\n").strip() if isinstance(text, str) else ""
    if not text or len(text) > LONGEST or "\0" in text:
        raise ValueError(f"Nội dung hướng dẫn cần từ 1 đến {LONGEST} ký tự.")
    if not isinstance(enabled, bool):
        raise ValueError("Chưa chọn bật hay tắt Agent điều phối.")
    if text == DEFAULT.read_text("utf-8").strip():
        (folder / "decision.md").unlink(missing_ok=True)  # follows later versions of the default
    else:
        _write(folder / "decision.md", text + "\n")
    _write(folder / "decision.json", json.dumps({"enabled": enabled}) + "\n")
    return read(folder)
