"""Features and inference for a pooled, direct residual correction to v4."""
from functools import lru_cache
import json

import numpy as np
import pandas as pd
from xgboost import Booster

FEATURES = ("region", "lead", "v4", "v4_first", "v4_delta", "city_v4",
            "sin_clock", "cos_clock", "weekday")


def matrix(paths, origins):
    paths = np.asarray(paths, dtype=np.float32)
    size, leads, regions = paths.shape
    utc = pd.DatetimeIndex(origins).tz_convert("UTC").tz_localize(None)
    times = utc.to_numpy(dtype="datetime64[ns]")[:, None] + np.arange(leads)*np.timedelta64(15, "m")
    local = pd.DatetimeIndex(times.ravel(), tz="UTC").tz_convert("America/New_York")
    angle = np.pi * (local.hour*4 + local.minute//15).to_numpy()/48
    shape = (size, leads, regions)
    fields = (
        np.arange(regions)[None, None, :],
        np.arange(1, leads+1)[None, :, None],
        paths,
        paths[:, :1, :],
        paths-paths[:, :1, :],
        paths.sum(axis=2, keepdims=True),
        np.sin(angle).reshape(size, leads, 1),
        np.cos(angle).reshape(size, leads, 1),
        local.day_of_week.to_numpy().reshape(size, leads, 1),
    )
    return np.column_stack([np.broadcast_to(field, shape).ravel() for field in fields]).astype(
        np.float32, copy=False
    )


@lru_cache(maxsize=8)
def load(serialized):
    booster = Booster(params={"nthread": 1})
    booster.load_model(bytearray(serialized.encode()))
    booster.set_param({"nthread": 1})
    configuration = json.loads(booster.save_config())["learner"]
    if (booster.feature_names != list(FEATURES)
        or configuration["objective"]["name"] != "reg:absoluteerror"
        or booster.num_boosted_rounds() > 100):
        raise ValueError("Direct candidate does not match the serving feature/model contract.")
    return booster


def predict(paths, origins, booster, shrinkage):
    residual = booster.inplace_predict(matrix(paths, origins)).reshape(paths.shape)
    return np.maximum(0, paths+shrinkage*residual)
