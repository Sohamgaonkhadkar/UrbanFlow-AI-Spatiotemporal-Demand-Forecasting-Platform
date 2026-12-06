"""Replay finalized historical count batches with explicit event and availability times."""
import json
from numbers import Integral
from time import time_ns

import numpy as np
import pandas as pd

from ml.advanced.core import HISTORY
from operations.contract import BASELINE, HORIZON, REGIONS, apply_package, canonical, digest
from operations.registry import error_metrics, load_package, status
from operations.storage import connection, verify
from service import InputError, STEP, TZ, timestamp


def utc(value):
    return pd.Timestamp(value).tz_convert("UTC").isoformat()


def instant(value):
    try:
        stamp = pd.Timestamp(value)
        if pd.isna(stamp) or stamp.tzinfo is None:
            raise ValueError
        return stamp.tz_convert(TZ)
    except (TypeError, ValueError) as exc:
        raise InputError("Supply an availability timestamp with an explicit UTC offset.") from exc


def ingest(path, contract, batch_id, records, source=None):
    if not batch_id or not records:
        raise ValueError("An ingestion batch needs an ID and at least one sealed bin.")
    if source is not None and not isinstance(source, dict):
        raise ValueError("Batch source provenance must be a JSON object.")
    if source and source.get("geography_sha256", contract["geography_sha256"]) != contract["geography_sha256"]:
        raise ValueError("Batch geography does not match the fitted serving regions.")
    bins = []
    for record in records:
        event, available = timestamp(record["event_time"]), instant(record["available_at"])
        counts = record["counts"]
        if available < event + STEP:
            raise ValueError("A complete bin cannot be available before its event interval ends.")
        if not isinstance(counts, list) or len(counts) != REGIONS or any(
            isinstance(count, bool) or not isinstance(count, Integral) or not 0 <= count < 2**31
            for count in counts
        ):
            raise ValueError("Each sealed bin requires 30 ordered nonnegative integer counts.")
        bins.append((utc(event), utc(available), [int(count) for count in counts]))
    bins.sort()
    if len({event for event, _, _ in bins}) != len(bins):
        raise ValueError("A batch contains duplicate event intervals.")
    checksum = digest(dict(bins=bins, source=source))
    with connection(path, write=True) as db:
        meta = verify(db, contract)
        previous = db.execute("SELECT checksum FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
        if previous:
            if previous["checksum"] != checksum:
                raise ValueError("Batch ID is already associated with a different payload.")
            return False
        additions = []
        for event, available, counts in bins:
            found = db.execute("SELECT available_at,counts FROM bins WHERE event_time=?", (event,)).fetchone()
            payload = canonical(counts)
            if found:
                if (found["available_at"], found["counts"]) != (available, payload):
                    raise ValueError("Conflicting rewrite of a finalized event interval.")
            else:
                if meta["clock"] and available < meta["clock"]:
                    raise ValueError("Cannot append a batch with availability earlier than the replay clock.")
                additions.append((event, available, payload, batch_id))
        db.execute("INSERT INTO batches(batch_id,checksum,provenance) VALUES(?,?,?)",
                   (batch_id, checksum, canonical(source)))
        db.executemany("INSERT INTO bins VALUES(?,?,?,?)", additions)
    return bool(additions)


def advance(path, contract, value):
    clock = utc(instant(value))
    with connection(path, write=True) as db:
        meta = verify(db, contract)
        if meta["clock"] and clock < meta["clock"]:
            raise ValueError("Replay clock cannot move backward. Start a fresh ledger to rerun.")
        db.execute("UPDATE meta SET clock=?", (clock,))
    return clock


def as_of(db, start, end, clock):
    return db.execute(
        "SELECT event_time,available_at,counts,batches.checksum AS batch_sha256,batches.provenance AS source_provenance FROM bins "
        "JOIN batches USING(batch_id) WHERE event_time>=? AND event_time<? AND available_at<=? ORDER BY event_time",
        (utc(start), utc(end), utc(clock)),
    ).fetchall()


def counts(rows):
    return np.asarray([json.loads(row["counts"]) for row in rows], dtype=np.float64)


def context(db, origin, issued_at):
    if issued_at != origin:
        raise InputError("Replay forecasts are issued at their event-time origin.")
    rows = as_of(db, origin-HISTORY*STEP, origin, issued_at)
    if len(rows) != HISTORY:
        raise InputError(f"Incomplete as-of forecast history: {len(rows)}/{HISTORY} sealed bins.")
    return rows


def predict(store, history, origin, horizon, package):
    values = store.forecast_context(history, origin, horizon)
    return apply_package(values, package, origin)


def issue(path, store, forecast_id, value, horizon):
    if not forecast_id or len(forecast_id) > 80 or not 1 <= horizon <= HORIZON:
        raise InputError("Specify a forecast ID and a horizon of 1–48 steps.")
    origin = timestamp(value)
    # Snapshot the model and input context. Run inference outside the write transaction.
    with connection(path) as db:
        meta = verify(db, store.release_contract)
        existing = db.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
        if existing:
            return existing_forecast(existing, origin, horizon)
        if not meta["clock"]:
            raise InputError("Set the historical replay clock before issuing a forecast.")
        if origin < store.cutoff:
            raise InputError("Replay origin precedes the frozen model's training cutoff.")
        issued_at = instant(meta["clock"])
        rows = context(db, origin, issued_at)
        model_id = db.execute("SELECT active FROM releases").fetchone()[0]
        package, checksum = load_package(db, model_id, store.release_contract)
        if package and instant(package["run"]["fit_end_exclusive"]) > origin:
            raise InputError("Replay origin precedes the active candidate's training cutoff.")
    values = predict(store, counts(rows), origin, horizon, package)
    payload = dict(
        forecast_id=forecast_id, mode="historical_replay", scope=meta["scope"],
        origin=origin.isoformat(), issued_at=issued_at.isoformat(),
        events=[(origin + k*STEP).isoformat() for k in range(horizon)],
        predictions=values.tolist(),
        provenance=dict(
            model_id=model_id, artifact_sha256=checksum, contract=store.release_contract,
            training_run=package["run"] if package else None,
            history_event_start=instant(rows[0]["event_time"]).isoformat(),
            history_event_end=instant(rows[-1]["event_time"]).isoformat(),
            history_sha256=digest([tuple(row) for row in rows]),
        ),
    )
    with connection(path, write=True) as db:
        existing = db.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
        if existing:
            return existing_forecast(existing, origin, horizon)
        clock = verify(db, store.release_contract)["clock"]
        active = db.execute("SELECT active FROM releases").fetchone()[0]
        if clock != utc(issued_at) or active != model_id:
            raise InputError("Replay clock or active model changed during inference. Retry the forecast.")
        payload["audit_order"] = time_ns()
        db.execute("INSERT INTO forecasts VALUES(?,?,?,?,?)",
                   (forecast_id, utc(origin), horizon, utc(issued_at), canonical(payload)))
    return payload


def existing_forecast(row, origin, horizon):
    if row["origin"] != utc(origin) or row["horizon"] != horizon:
        raise InputError("Forecast ID is already associated with a different request.")
    return json.loads(row["body"])


def scored(db, row, clock):
    body = json.loads(row["body"])
    origin = instant(row["origin"])
    observed = as_of(db, origin, origin + row["horizon"]*STEP, clock)
    completion = len(observed) / row["horizon"]
    score = None
    if completion == 1:
        actual = counts(observed)
        predicted = np.asarray(body["predictions"])
        score = error_metrics(actual, predicted)
        score["regions"] = [dict(region=r, **error_metrics(actual[:, r], predicted[:, r]))
                            for r in range(REGIONS)]
    return dict(forecast_id=row["forecast_id"], model_id=body["provenance"]["model_id"],
                origin=body["origin"], label_fraction=completion, metrics=score,
                scored_at=max(value["available_at"] for value in observed) if score is not None else None)


def forecast_result(path, contract, forecast_id):
    with connection(path) as db:
        meta = verify(db, contract)
        row = db.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
        if row is None:
            return None
        return dict(forecast=json.loads(row["body"]), evaluation=scored(db, row, instant(meta["clock"])))


def replay_history(path, forecast, region):
    """Reconstruct display context using the recorded issue time, even after a retry."""
    origin, issued = instant(forecast["origin"]), instant(forecast["issued_at"])
    with connection(path) as db:
        display = as_of(db, origin-192*STEP, origin, issued)
    history = [dict(datetime=instant(row["event_time"]).isoformat(), actual=json.loads(row["counts"])[region])
               for row in display]
    heatmap = [dict(region=index, activity=value)
               for index, value in enumerate(json.loads(display[-1]["counts"]))]
    return history, heatmap


def monitoring(path, contract):
    with connection(path) as db:
        return monitoring_state(db, contract)


def monitoring_state(db, contract):
    meta = verify(db, contract)
    report = dict(mode="historical_replay", scope=meta["scope"], as_of=meta["clock"],
                  registry=status(db, contract), freshness=None, missingness=None,
                  feature_shift=None, observed_error=None, latest_completed_error=None, retraining_signal=None)
    if not meta["clock"]:
        return report
    clock = instant(meta["clock"])
    end = clock.tz_convert("UTC").floor("15min").tz_convert(TZ)
    rows = as_of(db, end-HISTORY*STEP, end, clock)
    latest = db.execute("SELECT MAX(event_time) FROM bins WHERE available_at<=?", (utc(clock),)).fetchone()[0]
    age = (clock-instant(latest)-STEP).total_seconds()/60 if latest else None
    recent_due = as_of(db, end-4*STEP, end, clock)
    report["freshness"] = dict(minutes_after_latest_bin_close=age, recent_overdue_bins=4-len(recent_due),
                               warning=age is None or age >= 15 or len(recent_due) < 4)
    report["missingness"] = dict(expected=HISTORY, missing=HISTORY-len(rows))
    recent = as_of(db, end-96*STEP, end, clock)
    previous = as_of(db, end-(672+96)*STEP, end-672*STEP, clock)
    if len(recent) == len(previous) == 96:
        older, newer = counts(previous).mean(axis=0), counts(recent).mean(axis=0)
        shift = float(np.abs(newer-older).sum()/older.sum()) if older.sum() else None
        report["feature_shift"] = dict(feature="regional mean lag-1 count, trailing 24h vs 7 days earlier",
                                       relative_l1=shift, warning=shift is not None and shift >= .20)
    forecasts = db.execute("SELECT * FROM forecasts ORDER BY issued_at DESC,rowid DESC")
    for row in forecasts:
        evaluation = scored(db, row, clock)
        if report["observed_error"] is None:
            report["observed_error"] = evaluation
        if evaluation["metrics"] is not None:
            report["latest_completed_error"] = evaluation
            wape = evaluation["metrics"]["wape"]
            if wape is not None:
                report["retraining_signal"] = dict(
                    triggered=wape > 20, forecast_id=row["forecast_id"],
                    reason="Complete forecast outcomes available. Review before running offline candidate training.",
                )
            break
    return report


def export_training(path, contract, ids):
    """Export frozen v4 forecast paths and complete labels for offline calibration."""
    if len(set(ids)) != len(ids) or len(ids) < 3:
        raise ValueError("Provide at least three distinct forecast IDs for calibration.")
    with connection(path) as db:
        meta = verify(db, contract)
        if not meta["clock"]:
            raise ValueError("Advance the replay clock before exporting training labels.")
        clock = instant(meta["clock"])
        examples = []
        for forecast_id in ids:
            row = db.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
            if row is None:
                raise ValueError(f"Unknown forecast {forecast_id}.")
            body = json.loads(row["body"])
            if row["horizon"] != HORIZON or body["provenance"]["model_id"] != BASELINE:
                raise ValueError("Calibration export requires 48-step forecasts from frozen v4.")
            origin = instant(row["origin"])
            observed = as_of(db, origin, origin+HORIZON*STEP, clock)
            if len(observed) != HORIZON:
                raise ValueError(f"Labels for forecast {forecast_id} are incomplete.")
            examples.append(dict(
                forecast_id=forecast_id, origin=utc(origin), baseline=body["predictions"],
                actual=counts(observed).tolist(), history_sha256=body["provenance"]["history_sha256"],
                label_sha256=digest([tuple(value) for value in observed]),
                labels_available_at=max(value["available_at"] for value in observed),
            ))
        examples.sort(key=lambda e: e["origin"])
        origins = [instant(example["origin"]) for example in examples]
        if any(stop-start < HORIZON*STEP for start, stop in zip(origins, origins[1:])):
            raise ValueError("Calibration forecast paths must be nonoverlapping.")
        return dict(contract=contract, scope=meta["scope"], exported_as_of=utc(clock), examples=examples,
                    data_fingerprint=digest(examples))
