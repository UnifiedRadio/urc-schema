#!/usr/bin/env python3
"""
Sync mainstream CHIRP radio metadata into urc-schema/data/devices.json.

Data policy:
- devices.json is the runtime source of truth.
- values are hardware facts (ranges, limits, transport), not copyrighted text.
- manual additions and small corrections come from devices.manual.json.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import re
import sys
import types
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


THIS_FILE = Path(__file__).resolve()
URC_SCHEMA_ROOT = THIS_FILE.parent.parent
DEFAULT_MANUAL = URC_SCHEMA_ROOT / "data" / "devices.manual.json"
DEFAULT_OUTPUT = URC_SCHEMA_ROOT / "data" / "devices.json"


@dataclass(frozen=True)
class CuratedModel:
    urm_id: str
    vendor: str
    model: str


# Mainstream curated list. Intentionally not "all CHIRP radios".
CURATED_MODELS: list[CuratedModel] = [
    CuratedModel("baofeng_uv5r", "Baofeng", "UV-5R"),
    CuratedModel("baofeng_uv82", "Baofeng", "UV-82"),
    CuratedModel("baofeng_bf888s", "Baofeng", "BF-888S"),
    CuratedModel("baofeng_uv5x3", "BTECH", "UV-5X3"),
    CuratedModel("btech_uv50x3", "BTECH", "UV-50X3"),
    CuratedModel("retevis_h777", "Retevis", "H777"),
    CuratedModel("retevis_rt85", "Retevis", "RT85"),
    CuratedModel("yaesu_ft65", "Yaesu", "FT-65"),
    CuratedModel("yaesu_ft4xr", "Yaesu", "FT-4XR"),
    CuratedModel("yaesu_ft60r", "Yaesu", "FT-60R"),
    CuratedModel("yaesu_vx8r", "Yaesu", "VX-8R"),
    CuratedModel("kenwood_thd74", "Kenwood", "TH-D74"),
    CuratedModel("kenwood_thf6a", "Kenwood", "TH-F6A"),
    CuratedModel("kenwood_thk20a", "Kenwood", "TH-K20A"),
    CuratedModel("icom_icv86", "Icom", "IC-V86"),
    CuratedModel("icom_ict70a", "Icom", "IC-T70A"),
    CuratedModel("wouxun_kguv8d", "Wouxun", "KG-UV8D"),
    CuratedModel("wouxun_kguv9d", "Wouxun", "KG-UV9D"),
    CuratedModel("anytone_atd878uv", "AnyTone", "AT-D878UV"),
    CuratedModel("anytone_atd578uv", "AnyTone", "AT-D578UV"),
    CuratedModel("tyt_mduv380", "TYT", "MD-UV380"),
    CuratedModel("tyt_thuv8000", "TYT", "TH-UV8000"),
    CuratedModel("radioddity_gd77", "Radioddity", "GD-77"),
    CuratedModel("motorola_cls1410", "Motorola", "CLS1410"),
    CuratedModel("baofeng_dm5r", "Baofeng", "DM-5R"),
    CuratedModel("baofeng_uv17", "Baofeng", "UV-17"),
    CuratedModel("baofeng_uv16", "Baofeng", "UV-16"),
    CuratedModel("baofeng_uv21", "Baofeng", "UV-21"),
    CuratedModel("puxing_px888", "Puxing", "PX-888"),
    CuratedModel("linton_lt6100", "Linton", "LT-6100"),
    CuratedModel("rugged_gmrs5", "Rugged Radios", "GMRS-5"),
    CuratedModel("qyt_kt8900", "QYT", "KT-8900"),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sync CHIRP models into devices.json")
    parser.add_argument(
        "--chirp-root",
        required=True,
        help="Path to CHIRP source root (contains chirp/ package)",
    )
    parser.add_argument(
        "--manual",
        default=str(DEFAULT_MANUAL),
        help=f"Manual additions/overrides JSON (default: {DEFAULT_MANUAL})",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT),
        help=f"Output devices.json path (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--generated-at",
        default=None,
        help="Override generated_at timestamp for reproducible tests (RFC3339)",
    )
    return parser.parse_args()


def slug(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return re.sub(r"_+", "_", normalized)


def hz_to_mhz(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        as_num = float(value)
    except Exception:
        return None
    if as_num <= 0:
        return None
    if as_num > 5000:
        return round(as_num / 1_000_000.0, 4)
    return round(as_num, 4)


def normalize_ranges(raw_ranges: Any) -> list[list[float]]:
    ranges: list[list[float]] = []
    if not raw_ranges:
        return ranges
    for pair in raw_ranges:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            continue
        lo = hz_to_mhz(pair[0])
        hi = hz_to_mhz(pair[1])
        if lo is None or hi is None:
            continue
        lo2, hi2 = (lo, hi) if lo <= hi else (hi, lo)
        ranges.append([lo2, hi2])
    unique = sorted({(r[0], r[1]) for r in ranges})
    return [[lo, hi] for lo, hi in unique]


def dedupe_strings(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = value.strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        out.append(cleaned)
        seen.add(key)
    return out


def extract_features(radio_cls: Any) -> Optional[Any]:
    for factory in (
        lambda: radio_cls(None),
        lambda: radio_cls(),
    ):
        try:
            inst = factory()
            if hasattr(inst, "get_features"):
                return inst.get_features()
        except Exception:
            continue
    return None


def mode_list_from_features(features: Any) -> list[str]:
    modes = getattr(features, "valid_modes", None)
    if not modes:
        return ["FM"]
    out = [str(m).strip().upper() for m in modes if str(m).strip()]
    return dedupe_strings(out) or ["FM"]


def channels_from_features(features: Any) -> int:
    bounds = getattr(features, "memory_bounds", None)
    if isinstance(bounds, (list, tuple)) and len(bounds) == 2:
        try:
            lo = int(bounds[0])
            hi = int(bounds[1])
            if hi >= lo:
                return (hi - lo) + 1
        except Exception:
            pass
    return 128


def name_limit_from_features(features: Any) -> int:
    for attr in ("valid_name_length", "valid_name_chars"):
        value = getattr(features, attr, None)
        if isinstance(value, int) and value > 0:
            return value
    return 16


def aliases_from_class(radio_cls: Any, vendor: str, model: str) -> list[str]:
    aliases: list[str] = []
    alias_objs = getattr(radio_cls, "ALIASES", None) or []
    for alias_obj in alias_objs:
        alias_vendor = getattr(alias_obj, "VENDOR", vendor)
        alias_model = getattr(alias_obj, "MODEL", None)
        if alias_model:
            aliases.append(f"{slug(alias_vendor)}_{slug(alias_model)}")
            aliases.append(slug(alias_model))
    # Ensure canonical variants exist.
    aliases.append(f"{slug(vendor)}_{slug(model)}")
    aliases.append(slug(model))
    return dedupe_strings(aliases)


def extract_chirp_entries(
    chirp_root: Path,
    baseline_by_id: Optional[Dict[str, Dict[str, Any]]] = None,
) -> list[dict[str, Any]]:
    if not (chirp_root / "chirp").exists():
        raise RuntimeError(f"invalid CHIRP root: {chirp_root}")

    sys.path.insert(0, str(chirp_root))
    ensure_runtime_stubs()
    directory = importlib.import_module("chirp.directory")
    try:
        directory.import_drivers()
    except Exception as exc:
        print(
            f"warning: directory.import_drivers() raised {exc}; using partial registry",
            file=sys.stderr,
        )

    try:
        driver_map = getattr(directory, "DRV_TO_RADIO")
    except Exception as exc:
        raise RuntimeError(f"failed to access chirp.directory.DRV_TO_RADIO: {exc}") from exc

    radios = list(driver_map.values())
    by_key: dict[tuple[str, str], Any] = {}
    for radio_cls in radios:
        vendor = str(getattr(radio_cls, "VENDOR", "")).strip()
        model = str(getattr(radio_cls, "MODEL", "")).strip()
        if not vendor or not model:
            continue
        by_key[(vendor, model)] = radio_cls

    result: list[dict[str, Any]] = []
    missing: list[str] = []
    fallback_used = 0

    for curated in CURATED_MODELS:
        key = (curated.vendor, curated.model)
        radio_cls = by_key.get(key)
        if radio_cls is None:
            if baseline_by_id and curated.urm_id in baseline_by_id:
                result.append(dict(baseline_by_id[curated.urm_id]))
                fallback_used += 1
                continue
            missing.append(f"{curated.vendor} {curated.model}")
            continue

        features = extract_features(radio_cls)
        valid_bands = getattr(features, "valid_bands", None) if features is not None else None
        freq_ranges = normalize_ranges(valid_bands)
        max_channels = channels_from_features(features) if features is not None else 128
        max_name_chars = name_limit_from_features(features) if features is not None else 16
        valid_modes = mode_list_from_features(features) if features is not None else ["FM"]

        baud = getattr(radio_cls, "BAUD_RATE", None)
        baud_rate = int(baud) if isinstance(baud, int) and baud > 0 else None

        result.append(
            {
                "urm_id": curated.urm_id,
                "chirp_driver": curated.model,
                "vendor": curated.vendor,
                "model": curated.model,
                "aliases": aliases_from_class(radio_cls, curated.vendor, curated.model),
                "freq_ranges_mhz": freq_ranges,
                "max_channels": max_channels,
                "max_name_chars": max_name_chars,
                "valid_modes": valid_modes,
                "transport": "serial",
                "baud_rate": baud_rate,
            }
        )

    if missing:
        msg = "\n".join(f"  - {m}" for m in sorted(missing))
        raise RuntimeError(
            "missing curated models in CHIRP source:\n"
            f"{msg}\n"
            "update CURATED_MODELS or validate upstream model names"
        )

    if fallback_used:
        print(f"warning: used baseline fallback for {fallback_used} curated models", file=sys.stderr)

    return result


def ensure_runtime_stubs() -> None:
    # Some CHIRP drivers import pyserial at module import time. Keep sync script
    # runnable in lean CI environments by providing a minimal serial stub.
    if importlib.util.find_spec("serial") is not None:
        return

    serial_mod = types.ModuleType("serial")
    serial_tools_mod = types.ModuleType("serial.tools")
    serial_list_ports_mod = types.ModuleType("serial.tools.list_ports")

    class DummySerial:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.args = args
            self.kwargs = kwargs

    serial_mod.Serial = DummySerial
    serial_mod.SerialException = Exception
    serial_mod.tools = serial_tools_mod

    serial_tools_mod.list_ports = serial_list_ports_mod
    serial_list_ports_mod.comports = lambda: []

    sys.modules.setdefault("serial", serial_mod)
    sys.modules.setdefault("serial.tools", serial_tools_mod)
    sys.modules.setdefault("serial.tools.list_ports", serial_list_ports_mod)


def load_manual(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    manual_models = payload.get("manual_models") or []
    overrides = payload.get("overrides") or {}

    if not isinstance(manual_models, list):
        raise RuntimeError("manual_models must be a list")
    if not isinstance(overrides, dict):
        raise RuntimeError("overrides must be an object")

    normalized_overrides: Dict[str, Dict[str, Any]] = {}
    for key, value in overrides.items():
        if not isinstance(value, dict):
            continue
        normalized_overrides[str(key)] = value

    return manual_models, normalized_overrides


def merge_entries(
    chirp_entries: List[Dict[str, Any]],
    manual_models: List[Dict[str, Any]],
    overrides: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    merged: Dict[str, Dict[str, Any]] = {}

    for entry in chirp_entries:
        merged[entry["urm_id"]] = entry

    for manual in manual_models:
        if not isinstance(manual, dict) or "urm_id" not in manual:
            continue
        merged[str(manual["urm_id"])] = dict(manual)

    for urm_id, patch in overrides.items():
        existing = merged.get(urm_id)
        if existing is None:
            continue
        existing.update(patch)
        merged[urm_id] = existing

    for entry in merged.values():
        aliases = entry.get("aliases") or []
        if not isinstance(aliases, list):
            aliases = []
        entry["aliases"] = dedupe_strings([str(v) for v in aliases])
        entry["freq_ranges_mhz"] = normalize_ranges(entry.get("freq_ranges_mhz"))
        entry["max_channels"] = int(entry.get("max_channels") or 128)
        entry["max_name_chars"] = int(entry.get("max_name_chars") or 16)
        entry["valid_modes"] = dedupe_strings(
            [str(v).upper() for v in (entry.get("valid_modes") or ["FM"])]
        )
        transport = str(entry.get("transport") or "serial").lower()
        entry["transport"] = transport if transport in {"serial", "ble", "otg"} else "serial"
        baud = entry.get("baud_rate")
        entry["baud_rate"] = int(baud) if isinstance(baud, int) and baud > 0 else None

    return [merged[k] for k in sorted(merged.keys())]


def build_output(models: List[Dict[str, Any]], generated_at: Optional[str]) -> Dict[str, Any]:
    if generated_at is None:
        generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return {
        "_comment": (
            "Hardware specifications extracted from CHIRP-next and curated manually. "
            "Frequency ranges, channel counts, and name limits are facts about hardware "
            "— not copyrightable expression. See scripts/sync-chirp-models.py for automated update."
        ),
        "schema_version": "1",
        "generated_at": generated_at,
        "source": "CHIRP-next + manual curation",
        "total_models": len(models),
        "models": models,
    }


def main() -> int:
    args = parse_args()
    chirp_root = Path(args.chirp_root).resolve()
    manual_path = Path(args.manual).resolve()
    output_path = Path(args.output).resolve()

    baseline_by_id: Dict[str, Dict[str, Any]] = {}
    if output_path.exists():
        try:
            baseline_payload = json.loads(output_path.read_text(encoding="utf-8"))
            for model in baseline_payload.get("models", []):
                if isinstance(model, dict) and model.get("urm_id"):
                    baseline_by_id[str(model["urm_id"])] = model
        except Exception as exc:
            print(f"warning: failed to read baseline from {output_path}: {exc}", file=sys.stderr)

    chirp_entries = extract_chirp_entries(chirp_root, baseline_by_id or None)
    manual_models, overrides = load_manual(manual_path)
    merged_models = merge_entries(chirp_entries, manual_models, overrides)
    payload = build_output(merged_models, args.generated_at)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"wrote {output_path} ({len(merged_models)} models)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
