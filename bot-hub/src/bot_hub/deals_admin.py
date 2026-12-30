"""Nexora Deals configuration editor and batch file listing/download manager."""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .timeutil import iso

BATCH_FILE = re.compile(r"^Nexora_[A-Za-z0-9_-]+\.(json|csv)$")
MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024
ALLOWED_VENDORS = ("codex", "claude", "agy", "deepseek", "gemini")

POLICY_DEFAULTS = (
    ("target_per_source", 20, "Số offer mục tiêu mỗi nguồn (không phải quota)"),
    ("max_per_brand", 3, "Số offer mới tối đa mỗi thương hiệu trong 1 batch"),
    ("min_days_left", 3, "Số ngày còn hạn tối thiểu trước ngày hết hạn"),
    ("near_expiry_days", 7, "Cảnh báo offer sắp hết hạn trong vòng N ngày"),
    ("max_evidence_age_days", 14, "Tuổi tối đa của bằng chứng từ nguồn (ngày)"),
    ("max_pages_per_source", 60, "Số trang tối đa đọc mỗi nguồn/lượt"),
    ("target_openings", 20, "Số địa điểm Grand Opening mục tiêu mỗi lượt"),
    ("opening_lookback_days", 30, "Số ngày nhìn lại Grand Opening đã khai trương"),
    ("delay_seconds", 2, "Nghỉ tối thiểu giữa 2 request HTTP thường (giây)"),
    ("browser_delay_seconds", 6, "Nghỉ tối thiểu giữa 2 trang trên Firefox (giây)"),
)
POLICY_BOUNDS = {
    "target_per_source": (1, 100),
    "max_per_brand": (1, 20),
    "min_days_left": (0, 60),
    "near_expiry_days": (1, 60),
    "max_evidence_age_days": (1, 90),
    "max_pages_per_source": (1, 200),
    "target_openings": (0, 100),
    "opening_lookback_days": (1, 180),
    "delay_seconds": (1, 60),
    "browser_delay_seconds": (1, 60),
}
AVAILABLE_SOURCES = {
    "US": [
        {"key": "tickedcodes", "label": "TickedCodes", "regular": True},
        {"key": "coupons", "label": "Coupons.com", "regular": True},
        {"key": "dealnews", "label": "DealNews", "regular": True},
        {"key": "retailmenot", "label": "RetailMeNot (Tier 3)", "regular": False},
        {"key": "dontpayfull", "label": "DontPayFull (Tier 3)", "regular": False},
    ],
    "VN": [
        {"key": "pasgo", "label": "PasGo", "regular": True},
        {"key": "hasaki", "label": "Hasaki", "regular": True},
        {"key": "guardian", "label": "Guardian", "regular": True},
        {"key": "cellphones", "label": "CellphoneS", "regular": True},
    ],
}
DEFAULT_SOURCES = {
    market: [item["key"] for item in items if item["regular"]]
    for market, items in AVAILABLE_SOURCES.items()
}
ALLOWED_SOURCE_KEYS = {
    market: {item["key"] for item in items}
    for market, items in AVAILABLE_SOURCES.items()
}


def _atomic_write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_json(path: Path, default):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _batch_group(name: str) -> str:
    parts = name.split("_")
    return parts[1] if len(parts) > 1 else "Deals"


class DealsAdmin:
    def __init__(self, data_dir: Path, rules_dir: Path | None = None) -> None:
        self.data_dir = Path(data_dir)
        self.rules_dir = Path(rules_dir) if rules_dir else None

    @property
    def policy_override_path(self) -> Path:
        return self.data_dir / "policy-override.json"

    @property
    def crawl_config_path(self) -> Path:
        return self.data_dir / "crawl-config.json"

    @property
    def agent_path(self) -> Path:
        return self.data_dir / "agent.json"

    @property
    def batches_dir(self) -> Path:
        return self.data_dir / "batches"

    def _policy_specs(self) -> list[dict]:
        defaults = {key: (val, meaning) for key, val, meaning in POLICY_DEFAULTS}
        if self.rules_dir:
            md_path = self.rules_dir / "policy.md"
            if md_path.is_file():
                try:
                    for line in md_path.read_text(encoding="utf-8").splitlines():
                        cells = [c.strip() for c in line.strip().strip("|").split("|")]
                        if line.startswith("|") and len(cells) >= 3 and cells[0] in defaults:
                            defaults[cells[0]] = (int(cells[1]), cells[2])
                except (OSError, ValueError):
                    pass
        specs = []
        for key, default_val, _ in POLICY_DEFAULTS:
            val, meaning = defaults[key]
            low, high = POLICY_BOUNDS[key]
            specs.append({"key": key, "default": val, "meaning": meaning, "min": low, "max": high})
        return specs

    def get_config(self) -> dict:
        specs = self._policy_specs()
        overrides = _read_json(self.policy_override_path, {})
        if not isinstance(overrides, dict):
            overrides = {}
        policy_values = {}
        for spec in specs:
            key = spec["key"]
            raw = overrides.get(key)
            if type(raw) is int and spec["min"] <= raw <= spec["max"]:
                policy_values[key] = raw
            else:
                policy_values[key] = spec["default"]

        raw_crawl = _read_json(self.crawl_config_path, {})
        if not isinstance(raw_crawl, dict):
            raw_crawl = {}
        markets = {"US": True, "VN": True}
        if isinstance(raw_crawl.get("markets"), dict):
            for m in ("US", "VN"):
                if isinstance(raw_crawl["markets"].get(m), bool):
                    markets[m] = raw_crawl["markets"][m]
        sources = {m: list(v) for m, v in DEFAULT_SOURCES.items()}
        if isinstance(raw_crawl.get("sources"), dict):
            for m, allowed in ALLOWED_SOURCE_KEYS.items():
                if isinstance(raw_crawl["sources"].get(m), list):
                    sources[m] = [s for s in raw_crawl["sources"][m] if isinstance(s, str) and s in allowed]

        raw_agent = _read_json(self.agent_path, {})
        if not isinstance(raw_agent, dict):
            raw_agent = {}
        vendors = []
        if isinstance(raw_agent.get("vendors"), list):
            for item in raw_agent["vendors"]:
                if isinstance(item, dict) and item.get("vendor") in ALLOWED_VENDORS:
                    vendors.append({
                        "vendor": item["vendor"],
                        "model": str(item.get("model") or "")[:80],
                        "effort": str(item.get("effort") or "")[:40],
                    })
        timeout_seconds = raw_agent.get("timeout_seconds", 900)
        total_seconds = raw_agent.get("total_seconds", 2400)
        if type(timeout_seconds) is not int or not 30 <= timeout_seconds <= 3600:
            timeout_seconds = 900
        if type(total_seconds) is not int or not 60 <= total_seconds <= 14400:
            total_seconds = 2400

        return {
            "policy": policy_values,
            "policy_specs": specs,
            "has_policy_override": self.policy_override_path.is_file(),
            "crawl": {"markets": markets, "sources": sources},
            "available_sources": AVAILABLE_SOURCES,
            "agent": {
                "vendors": vendors,
                "timeout_seconds": timeout_seconds,
                "total_seconds": total_seconds,
            },
            "allowed_vendors": list(ALLOWED_VENDORS),
        }

    def save_config(self, payload: object) -> dict:
        if not isinstance(payload, dict):
            raise ValueError("Dữ liệu cấu hình không hợp lệ.")
        specs_by_key = {spec["key"]: spec for spec in self._policy_specs()}

        if "policy" in payload:
            raw_policy = payload["policy"]
            if not isinstance(raw_policy, dict):
                raise ValueError("policy phải là object.")
            clean_policy = {}
            for key, spec in specs_by_key.items():
                if key not in raw_policy:
                    continue
                val = raw_policy[key]
                if type(val) is not int or not spec["min"] <= val <= spec["max"]:
                    raise ValueError(f"{key} phải là số nguyên từ {spec['min']} đến {spec['max']}.")
                if val != spec["default"]:
                    clean_policy[key] = val
            if clean_policy:
                _atomic_write_json(self.policy_override_path, clean_policy)
            elif self.policy_override_path.is_file():
                self.policy_override_path.unlink()

        if "crawl" in payload:
            raw_crawl = payload["crawl"]
            if not isinstance(raw_crawl, dict):
                raise ValueError("crawl phải là object.")
            raw_markets = raw_crawl.get("markets")
            raw_sources = raw_crawl.get("sources")
            if not isinstance(raw_markets, dict) or not isinstance(raw_sources, dict):
                raise ValueError("crawl cần đủ markets và sources.")
            markets = {}
            sources = {}
            for m in ("US", "VN"):
                if not isinstance(raw_markets.get(m), bool):
                    raise ValueError(f"markets.{m} phải là boolean.")
                markets[m] = raw_markets[m]
                chosen = raw_sources.get(m)
                if not isinstance(chosen, list):
                    raise ValueError(f"sources.{m} phải là danh sách.")
                deduped = []
                for item in chosen:
                    if not isinstance(item, str) or item not in ALLOWED_SOURCE_KEYS[m]:
                        raise ValueError(f"Nguồn không hợp lệ cho {m}: {item}")
                    if item not in deduped:
                        deduped.append(item)
                sources[m] = deduped
            _atomic_write_json(self.crawl_config_path, {"markets": markets, "sources": sources})

        if "agent" in payload:
            raw_agent = payload["agent"]
            if not isinstance(raw_agent, dict):
                raise ValueError("agent phải là object.")
            timeout_s = raw_agent.get("timeout_seconds", 900)
            total_s = raw_agent.get("total_seconds", 2400)
            if type(timeout_s) is not int or not 30 <= timeout_s <= 3600:
                raise ValueError("timeout_seconds phải từ 30 đến 3600.")
            if type(total_s) is not int or not 60 <= total_s <= 14400:
                raise ValueError("total_seconds phải từ 60 đến 14400.")
            raw_vendors = raw_agent.get("vendors", self.get_config()["agent"]["vendors"])  # chosen in AI & Provider
            if not isinstance(raw_vendors, list) or len(raw_vendors) > 6:
                raise ValueError("vendors phải là danh sách tối đa 6 mục.")
            vendors = []
            seen = set()
            for item in raw_vendors:
                if not isinstance(item, dict) or item.get("vendor") not in ALLOWED_VENDORS:
                    raise ValueError("Vendor agent chỉ nhận codex, claude, agy, deepseek hoặc gemini.")
                v = item["vendor"]
                model = item.get("model", "")
                effort = item.get("effort", "")
                if not isinstance(model, str) or not isinstance(effort, str):
                    raise ValueError("model và effort phải là chuỗi.")
                row = (v, model.strip()[:80], effort.strip()[:40])
                if row in seen:
                    raise ValueError(f"Model bị lặp: {v}")
                seen.add(row)
                vendors.append(dict(zip(("vendor", "model", "effort"), row)))
            _atomic_write_json(self.agent_path, {
                "timeout_seconds": timeout_s,
                "total_seconds": total_s,
                "vendors": vendors,
            })

        return self.get_config()

    def reset_policy(self) -> dict:
        if self.policy_override_path.is_file():
            self.policy_override_path.unlink()
        return self.get_config()

    def list_batches(self, limit: int = 50) -> dict:
        if not self.batches_dir.is_dir():
            return {"batches": [], "total_files": 0, "pending_batches": 0}
        imported = _read_json(self.data_dir / "imported.json", {})
        if not isinstance(imported, dict):
            imported = {}
        entries = []
        for path in self.batches_dir.glob("Nexora_*.json"):
            if path.name.endswith((".evidence.json", ".report.json")):
                continue
            if not BATCH_FILE.fullmatch(path.name) or not path.is_file():
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            csv_path = path.with_suffix(".csv")
            csv_info = None
            if csv_path.is_file() and BATCH_FILE.fullmatch(csv_path.name):
                try:
                    csv_info = {"name": csv_path.name, "bytes": csv_path.stat().st_size}
                except OSError:
                    csv_info = None
            rows = _read_json(path, None)
            if isinstance(rows, list):
                row_count = len(rows)
                imported_count = sum(
                    1 for r in rows if isinstance(r, dict) and str(r.get("external_id") or "") in imported
                )
            else:
                row_count = 0
                imported_count = 0
            pending_count = max(0, row_count - imported_count)
            entries.append({
                "name": path.name,
                "group": _batch_group(path.name),
                "bytes": stat.st_size,
                "modified_at": iso(datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)),
                "rows": row_count,
                "imported": imported_count,
                "pending": pending_count,
                "csv": csv_info,
                "_mtime": stat.st_mtime,
            })
        entries.sort(key=lambda item: item["_mtime"], reverse=True)
        pending_batches = sum(1 for e in entries if e["pending"] > 0)
        for item in entries:
            item.pop("_mtime", None)
        return {
            "batches": entries[: max(1, min(100, limit))],
            "total_files": len(entries),
            "pending_batches": pending_batches,
        }

    def resolve_batch_file(self, filename: str) -> tuple[Path, str] | None:
        if not BATCH_FILE.fullmatch(filename):
            return None
        if not self.batches_dir.is_dir():
            return None
        try:
            root_real = os.path.realpath(self.batches_dir)
            target_real = os.path.realpath(self.batches_dir / filename)
            if os.path.normcase(os.path.dirname(target_real)) != os.path.normcase(root_real):
                return None
            path = Path(target_real)
            info = os.lstat(self.batches_dir / filename)
            if not path.is_file() or info.st_size > MAX_DOWNLOAD_BYTES:
                return None
            if (info.st_mode & 0o170000) == 0o120000:  # refuse symlink
                return None
        except OSError:
            return None
        content_type = "application/json; charset=utf-8" if filename.endswith(".json") else "text/csv; charset=utf-8"
        return path, content_type
