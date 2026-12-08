"""Archive scheduled next-day point forecasts and score later eligible TLC outcomes."""
from __future__ import annotations

import argparse
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
import json
import os

import numpy as np
import pandas as pd

from . import snapshots

SCOPE = "experimental_next_day_city_sentinel"
STEPS = 48


def write_once(path: Path, body: dict) -> None:
    """Publish a fully written immutable JSON record without replacing a prior writer."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as temp:
        name = Path(temp.name)
        json.dump(body, temp, sort_keys=True, separators=(",", ":"))
        temp.write("\n")
        temp.flush()
        os.fsync(temp.fileno())
    try:
        os.link(name, path)
    except FileExistsError:
        if json.loads(path.read_text()) != body:
            raise ValueError(f"An immutable record already exists at {path.name}.") from None
    finally:
        name.unlink(missing_ok=True)


def issue(model, state: Path, stamp):
    from .api import NY, StartRequest

    stamp = stamp.tz_convert(NY)
    day = stamp.date()
    path = state / "forecasts" / f"{day}.json"
    if path.exists():
        return json.loads(path.read_text())
    target = pd.Timestamp(datetime.combine(day + timedelta(days=1), time(12))).tz_localize(NY)
    body = StartRequest(datetime=target.isoformat(), horizon=STEPS)
    meta, dates, ticks, _, _, _ = model.forecast(body, stamp)
    _, _, _, identities = model.snapshot(stamp)
    if snapshots.canonical_digest(identities) != meta["input_snapshot_sha256"]:
        raise ValueError("TLC inputs changed during issuance. Retry against a consistent archive.")
    record = {"scope": SCOPE, "id": day.isoformat(), "forecast": meta, "valid_times": dates,
              "zone_ids": list(snapshots.ZONE_IDS), "prediction_cents": ticks.tolist(),
              "input_tlc_versions": identities}
    record["forecast_sha256"] = snapshots.canonical_digest(record)
    write_once(path, record)
    return record


def initialize_forecast(path):
    record = json.loads(path.read_text())
    expected = record.pop("forecast_sha256")
    if (snapshots.canonical_digest(record) != expected or record["scope"] != SCOPE
            or tuple(record["zone_ids"]) != snapshots.ZONE_IDS or len(record["valid_times"]) != STEPS):
        raise ValueError("Invalid archived forecast.")
    return {**record, "forecast_sha256": expected}


def evaluate(state: Path, stamp):
    from .api import NY

    available = snapshots.versions(state, stamp)
    outcomes = []
    if not available:
        return outcomes
    for path in sorted((state / "forecasts").glob("*.json")):
        record = initialize_forecast(path)
        issue_time = pd.Timestamp(record["forecast"]["issued_at"])
        dates = pd.to_datetime(record["valid_times"], utc=True).tz_convert(NY)
        local = dates.tz_localize(None)
        if (not (dates > issue_time).all() or not (dates[1:] - dates[:-1] == pd.Timedelta(minutes=15)).all()
                or len(set(local.to_period("M"))) != 1):
            raise ValueError("An archived forecast has invalid valid times.")
        month = local[0].to_period("M")
        if month not in available:
            continue
        choice = available[month]
        eligible_at, version, _, _ = choice
        if eligible_at <= issue_time or str(month) in record["input_tlc_versions"]:
            raise ValueError("Scoring requires outcomes first collected after the forecast.")
        result_path = state / "scores" / record["id"] / f"{version}.json"
        if result_path.exists():
            outcomes.append(json.loads(result_path.read_text()))
            continue
        dataset = snapshots.actuals(choice)
        slots = ((local - month.start_time) // pd.Timedelta(minutes=15)).to_numpy()
        if not dataset["valid"][slots].all():
            body = {"status": "excluded", "reason": "TLC local timestamps are ambiguous on DST transition days."}
        else:
            predicted = np.array(record["prediction_cents"], dtype=float) / 100
            actual = dataset["counts"][slots]
            if predicted.shape != actual.shape or not np.isfinite(predicted).all() or (predicted < 0).any():
                raise ValueError("Archived predictions do not match the TLC panel.")
            err = predicted - actual
            body = {"status": "scored", "points": int(actual.size), "actual": int(actual.sum()),
                    "absolute_error": float(abs(err).sum()), "signed_error": float(err.sum())}
        result = {**body, "forecast_id": record["id"], "forecast_sha256": record["forecast_sha256"],
                  "outcome_sha256": version, "outcome_month": str(month),
                  "outcome_available_at": eligible_at.isoformat(), "scored_at": stamp.isoformat()}
        write_once(result_path, result)
        outcomes.append(result)
    return outcomes


def report(state: Path | None):
    if state is None:
        return {"status": "archive_unconfigured", "scope": SCOPE, "issued": 0, "scored": 0,
                "awaiting_outcomes": 0, "excluded": 0, "metrics": None, "latest_issued_at": None}
    archives = {}
    for path in sorted((state / "forecasts").glob("*.json")):
        record = initialize_forecast(path)
        archives[path.stem] = (record["forecast_sha256"], record["forecast"]["issued_at"])
    versions = {}
    for path in sorted((state / "scores").glob("*/*.json")):
        value = json.loads(path.read_text())
        record = archives.get(value["forecast_id"])
        if not record or value["forecast_sha256"] != record[0]:
            raise ValueError("An outcome does not match its archived issuance.")
        key = (pd.Timestamp(value["outcome_available_at"]), value["outcome_sha256"])
        prior = versions.get(value["forecast_id"])
        if prior is None or key > prior[0]:
            versions[value["forecast_id"]] = (key, value)
    complete = [row for _, row in versions.values() if row["status"] == "scored"]
    points = sum(row["points"] for row in complete)
    count = sum(row["actual"] for row in complete)
    error = sum(row["absolute_error"] for row in complete)
    signed = sum(row["signed_error"] for row in complete)
    metrics = {"points": points, "actual": count, "mae": error / points, "bias": signed / points,
               "wape_pct": 100 * error / count if count else None} if points else None
    latest = max((pd.Timestamp(stamp) for _, stamp in archives.values()), default=None)
    return {"scope": SCOPE, "status": "monitoring" if archives else "awaiting_first_issuance",
            "issued": len(archives), "scored": len(complete), "awaiting_outcomes": len(archives) - len(versions),
            "excluded": len(versions) - len(complete), "metrics": metrics,
            "latest_issued_at": latest.isoformat() if latest is not None else None}


def main():
    from .api import BUNDLE, ModernRegistry

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("action", choices=["issue", "score", "status"])
    args = parser.parse_args()
    stamp = pd.Timestamp(datetime.now(timezone.utc))
    if args.action == "issue":
        issue(ModernRegistry(BUNDLE, args.state), args.state, stamp)
    if args.action == "score":
        evaluate(args.state, stamp)
    print(json.dumps(report(args.state), indent=2))


if __name__ == "__main__":
    main()
