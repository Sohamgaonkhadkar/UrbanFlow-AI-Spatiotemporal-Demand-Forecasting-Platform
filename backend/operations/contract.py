"""The portable release contract uses JSON and the existing frozen v4 model."""
from hashlib import sha256
import json
import re

import numpy as np
import pandas as pd

BASELINE = "v4_calendar_feedback"
TZ = "America/New_York"
REGIONS = 30
HORIZON = 48
TARGET = "retained_completed_yellow_taxi_pickups_fixed_kmeans_30"
MODEL_ID = re.compile(r"[a-z0-9][a-z0-9_\-]{0,79}")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def contract(manifest):
    hashes = manifest["sha256"]
    return dict(
        version=1, target=TARGET, timezone=TZ, regions=REGIONS, horizon=HORIZON,
        step_minutes=15, base_sha256=hashes["candidate_v4.joblib"],
        geography_sha256=hashes["geography.json"],
        feature_schema_sha256=hashes["feature_schema.json"],
    )


def validate_package(package, expected):
    if package.get("contract") != expected:
        raise ValueError("Candidate target, geography, feature schema or base model is incompatible.")
    model_id = package.get("model_id")
    if not isinstance(model_id, str) or not MODEL_ID.fullmatch(model_id) or model_id == BASELINE:
        raise ValueError("Invalid candidate model ID.")
    if package.get("scope") not in {"historical", "fixture"}:
        raise ValueError("Unsupported release scope.")
    if not isinstance(package.get("run"), dict) or not package["run"].get("run_id"):
        raise ValueError("Candidate is missing training run provenance.")
    if pd.Timestamp(package["run"].get("fit_end_exclusive")).tzinfo is None:
        raise ValueError("Candidate training cutoff needs a UTC offset.")
    if package.get("type") == "v4_additive":
        offsets = np.asarray(package.get("offsets"), dtype=float)
        if offsets.shape != (HORIZON, REGIONS) or not np.isfinite(offsets).all():
            raise ValueError("Expected 48 by 30 finite offsets.")
    elif package.get("type") == "v4_direct_residual":
        from operations.direct import FEATURES, load
        if (package.get("correction_features") != list(FEATURES)
            or package.get("shrinkage") != .5
            or not isinstance(package.get("booster"), str)
            or len(package["booster"]) > 2_000_000):
            raise ValueError("Invalid packaged direct residual model.")
        load(package["booster"])
    else:
        raise ValueError("Unsupported model type.")


def apply_package(predictions, package, origin=None):
    if package is None:
        return predictions
    if package["type"] == "v4_direct_residual":
        from operations.direct import load, predict
        return predict(predictions[None, :, :], [origin], load(package["booster"]), package["shrinkage"])[0]
    offsets = np.asarray(package["offsets"], dtype=float)
    return np.maximum(0, predictions + offsets[:predictions.shape[-2]])
