"""Read immutable aggregate TLC versions for the frozen modern registry."""
from __future__ import annotations

from functools import lru_cache
from hashlib import file_digest, sha256
from pathlib import Path
import json
import re

import numpy as np
import pandas as pd

CONTRACT = "tlc-zone-quarter-hour-v1"
RESERVED = frozenset({"2026-11", "2026-12", "2027-01"})
ZONE_IDS = tuple(range(2, 264))


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def canonical_digest(value) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def versions(state: Path, cutoff) -> dict:
    available = {}
    for path in sorted((state / "versions").glob("*/*/manifest.json")):
        month, identity = path.parent.parent.name, path.parent.name
        if month in RESERVED:
            continue
        if not re.fullmatch(r"20\d\d-(?:0[1-9]|1[0-2])", month) or not re.fullmatch(r"[0-9a-f]{64}", identity):
            raise ValueError("Invalid immutable TLC version path.")
        manifest = json.loads(path.read_text())
        stamp = pd.Timestamp(manifest["available_at"])
        period = pd.Period(month, freq="M")
        close = (period + 1).start_time.tz_localize("America/New_York")
        if (manifest["month"] != month or manifest["contract"] != CONTRACT
                or manifest["source"]["sha256"] != identity or tuple(manifest["zone_ids"]) != ZONE_IDS
                or stamp.tzinfo is None or stamp < close):
            raise ValueError("Incompatible TLC version manifest.")
        if stamp > cutoff:
            continue
        choice = (stamp, identity, path)
        if period not in available or choice > available[period][:3]:
            available[period] = (*choice, manifest)
    return available


@lru_cache(maxsize=32)
def arrays(path: Path, expected: str) -> dict:
    if digest(path) != expected:
        raise ValueError("TLC aggregate checksum mismatch.")
    with np.load(path, allow_pickle=False) as archive:
        return {name: archive[name] for name in archive.files}


def profile(choice):
    _, _, path, manifest = choice
    data = arrays(path.parent / "profile.npz", manifest["files"]["profile.npz"])
    if (data["sums"].shape != (672, len(ZONE_IDS)) or data["n"].shape != (672,)
            or (data["sums"] < 0).any() or (data["n"] <= 0).any()):
        raise ValueError("Incomplete TLC profile.")
    return data["sums"], data["n"]


def actuals(choice):
    _, _, path, manifest = choice
    data = arrays(path.parent / "actuals.npz", manifest["files"]["actuals.npz"])
    rows = pd.Period(manifest["month"], freq="M").days_in_month * 96
    if (tuple(data["zone_ids"]) != ZONE_IDS or data["counts"].shape != (rows, len(ZONE_IDS))
            or data["valid"].shape != (rows,) or data["valid"].dtype != np.bool_
            or (data["counts"] < 0).any()):
        raise ValueError("Incompatible TLC actuals.")
    return data
