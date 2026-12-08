"""Experimental TLC forecasts, with a registry independent of historical v4."""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Literal
import json
import os

from fastapi import APIRouter, HTTPException
import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from .seasonal import DISTANCES, METHODS, candidates, lead_bucket, routed_forecast, seasonal_components
from . import snapshots

NY = "America/New_York"
BUNDLE = Path(__file__).resolve().parent / "bundle"
router = APIRouter(prefix="/modern", tags=["Experimental modern TLC"])
Level = Literal["city", "borough", "region", "zone"]


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    datetime: str = Field(min_length=10, max_length=40)
    horizon: int = Field(default=48, ge=1, le=48, strict=True)


class TargetRequest(StartRequest):
    level: Level
    location_id: int | str | None = None


def clock():
    return pd.Timestamp(datetime.now(timezone.utc)).tz_convert(NY)


def quarter_ceiling(issue):
    return issue.tz_convert("UTC").ceil("15min").tz_convert(NY)


def local_start(value):
    try:
        stamp = pd.Timestamp(datetime.fromisoformat(value))
        if stamp.tzinfo is not None:
            return stamp.tz_convert(NY)
        return pd.DatetimeIndex([stamp]).tz_localize(NY, ambiguous="raise", nonexistent="raise")[0]
    except (ValueError, OverflowError) as exc:
        raise ValueError("Use a valid ISO forecast start in New York. Include the UTC offset during clock changes.") from exc


class ModernRegistry:
    def __init__(self, directory, state=None):
        self.state = Path(state) if state else None
        file = directory / "registry.json"
        raw = file.read_bytes()
        self.digest = sha256(raw).hexdigest()
        self.manifest = json.loads(raw)
        self.zones = self.manifest["zones"]
        self.regions = self.manifest["regions"]
        self.boroughs = self.manifest["fit"]["borough_order"]
        self.frozen_at = pd.Timestamp(self.manifest["frozen_at"])
        if (self.manifest["state"], self.manifest["independent_gate"]) != ("experimental_frozen", "pending"):
            raise ValueError("The preview accepts only the frozen experimental registry.")
        if len(self.zones) != 262 or len(self.regions) != 30:
            raise ValueError("The registry geography is incomplete.")
        self.zone_borough = np.array([self.boroughs.index(z["borough"]) for z in self.zones])
        region_ids = [region["id"] for region in self.regions]
        self.zone_region = np.array([region_ids.index(z["region"]) for z in self.zones])
        if any(self.regions[index]["borough"] != zone["borough"] for index, zone in zip(self.zone_region, self.zones)):
            raise ValueError("A region crosses borough boundaries.")
        self.panels, self.available = {}, {}
        for key, profile in self.manifest["profiles"].items():
            name = profile["file"]
            path = directory / name
            if sha256(path.read_bytes()).hexdigest() != self.manifest["files"][name]:
                raise ValueError(f"Profile digest failed for {key}.")
            month = pd.Period(key, freq="M")
            self.available[month] = pd.Timestamp(profile["available_at"])
            with np.load(path, allow_pickle=False) as archive:
                summed, n = archive["sums"], archive["n"]
                if summed.shape != (672, len(self.zones)) or n.shape != (672,) or (summed < 0).any() or (n <= 0).any():
                    raise ValueError(f"Invalid weekly profile for {key}.")
                self.panels[month] = (summed, n)
        for lead in DISTANCES:
            policy = self.manifest["policy"][lead]
            fit = self.manifest["fit"]["leads"][lead]
            coef = np.asarray(fit["coefficients"])
            correction = np.asarray(fit["multipliers"])
            if (set(policy) != set(self.boroughs) or not set(policy.values()) <= set(METHODS)
                    or coef.shape != (len(self.boroughs), 4) or (coef < 0).any()
                    or not np.allclose(coef.sum(axis=1), 1)
                    or correction.shape != (len(self.boroughs),) or not np.all((.65 <= correction) & (correction <= 1.2))):
                raise ValueError(f"Invalid frozen routing policy for {lead}.")

    def eligible(self, issue):
        if issue < self.frozen_at:
            raise ValueError("Forecast issuance precedes this model freeze.")
        return [month for month in sorted(self.available) if self.available[month] <= issue]

    def snapshot(self, issue):
        eligible = self.eligible(issue)
        panels = dict(self.panels)
        identities = {str(m): self.manifest["profiles"][str(m)]["tlc_sha256"] for m in eligible}
        availability = {m: self.available[m] for m in eligible}
        if self.state:
            for month, choice in snapshots.versions(self.state, issue).items():
                stamp, identity, _, _ = choice
                if identities.get(str(month)) != identity and (month not in availability or stamp > availability[month]):
                    panels[month] = snapshots.profile(choice)
                    availability[month] = stamp
                    identities[str(month)] = identity
        return panels, sorted(availability), availability, identities

    def metadata(self, issue, eligible, availability, identities):
        if not eligible:
            raise ValueError("No eligible TLC profiles are available.")
        latest = eligible[-1]
        return {
            "mode": "modern_experimental", "model_family": self.manifest["family"],
            "model_version": self.manifest["version"], "registry_sha256": self.digest,
            "independent_release_gate": self.manifest["independent_gate"], "issued_at": issue.isoformat(),
            "latest_eligible_tlc_month": str(latest), "latest_eligible_tlc_available_at": availability[latest].isoformat(),
            "input_snapshot_sha256": snapshots.canonical_digest(identities),
            "weather_used": False, "uncertainty": self.manifest["uncertainty"], "timezone": NY,
        }

    def catalog(self, issue):
        earliest = quarter_ceiling(issue)
        _, eligible, availability, identities = self.snapshot(issue)
        return {
            **self.metadata(issue, eligible, availability, identities),
            "earliest_start": earliest.isoformat(),
            "latest_start_date": str((issue.tz_localize(None).normalize() + DISTANCES["6m"]).date()),
            "zones": self.zones, "regions": self.regions, "boroughs": self.boroughs,
        }

    def forecast(self, request, issue):
        start = local_start(request.datetime)
        if start.minute % 15 or start.second or start.microsecond or start.nanosecond:
            raise ValueError("Forecast start must be on a 15-minute boundary.")
        if start < issue:
            raise ValueError("Choose a forecast start at or after the current issue time.")
        lead = lead_bucket(issue, start)
        panels, eligible, availability, identities = self.snapshot(issue)
        properties = self.metadata(issue, eligible, availability, identities)
        fit = self.manifest["fit"]["leads"][lead]
        policy = self.manifest["policy"][lead]
        dates = pd.date_range(start, periods=request.horizon, freq="15min")
        wall = dates.tz_localize(None)
        months = wall.to_period("M")
        forecast = np.empty((len(dates), len(self.zones)))
        for month in months.unique():
            take = months == month
            features = seasonal_components(panels, eligible, wall[take])
            preds = candidates(features, self.zone_borough, np.asarray(fit["coefficients"]), np.asarray(fit["multipliers"]))
            forecast[take] = routed_forecast(preds, self.zone_borough, [policy[b] for b in self.boroughs])
        if not np.isfinite(forecast).all() or (forecast < 0).any():
            raise ValueError("The registered model produced invalid forecasts.")
        # Round once in integer cents. Every higher-level forecast sums the same zone values.
        ticks = np.rint(forecast * 100).astype(np.int64)
        region = np.column_stack([ticks[:, self.zone_region == i].sum(axis=1) for i in range(len(self.regions))])
        borough = np.column_stack([ticks[:, self.zone_borough == i].sum(axis=1) for i in range(len(self.boroughs))])
        city = ticks.sum(axis=1)
        properties.update(forecast_start=start.isoformat(), forecast_start_distance=lead,
                          seconds_to_start=(start - issue).total_seconds(), routing=policy,
                          horizon=request.horizon, step_minutes=15)
        return properties, [stamp.isoformat() for stamp in dates], ticks, region, borough, city

    def target(self, level, loc, blocks):
        zones, regions, boroughs, city = blocks
        if level == "city" and loc is None:
            return "New York City", city
        if level == "borough" and loc in self.boroughs:
            return loc, boroughs[:, self.boroughs.index(loc)]
        if level in ("zone", "region") and type(loc) is int:
            lookup, table = (self.zones, zones) if level == "zone" else (self.regions, regions)
            for i, item in enumerate(lookup):
                if item["id"] == loc:
                    return item["name"], table[:, i]
        raise ValueError("Choose a valid location ID for the requested spatial level.")


@lru_cache(maxsize=1)
def registry():
    return ModernRegistry(BUNDLE, os.getenv("URBANFLOW_MODERN_STATE_DIR"))


def available_registry():
    environment = os.getenv("VERCEL_ENV")
    if environment == "preview" or (not environment and os.getenv("URBANFLOW_MODERN_EXPERIMENT") == "1"):
        return registry()
    raise HTTPException(404, "Experimental modern forecasts are available in preview only.")


@router.get("/catalog")
def catalog():
    model = available_registry()
    try:
        return model.catalog(clock())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/predict")
def predict(body: TargetRequest):
    model = available_registry()
    try:
        meta, dates, *blocks = model.forecast(body, clock())
        name, values = model.target(body.level, body.location_id, blocks)
        return {**meta, "location": {"level": body.level, "id": body.location_id, "name": name},
                "forecast": [{"datetime": stamp, "prediction": value / 100} for stamp, value in zip(dates, values.tolist())]}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/predict/batch")
def predict_batch(body: StartRequest):
    model = available_registry()
    try:
        meta, dates, zones, regions, boroughs, city = model.forecast(body, clock())
        return {
            **meta, "ids": {"zones": [z["id"] for z in model.zones], "regions": [r["id"] for r in model.regions],
                            "boroughs": model.boroughs},
            "forecast": [{"datetime": stamp, "zones": z, "regions": r, "boroughs": b, "city": c}
                         for stamp, z, r, b, c in zip(dates, (zones / 100).tolist(), (regions / 100).tolist(),
                                                      (boroughs / 100).tolist(), (city / 100).tolist())],
        }
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

@router.get("/monitoring")
def monitoring():
    from .monitor import report

    model = available_registry()
    now = clock()
    _, eligible, availability, identities = model.snapshot(now)
    return {**report(model.state), **model.metadata(now, eligible, availability, identities)}
