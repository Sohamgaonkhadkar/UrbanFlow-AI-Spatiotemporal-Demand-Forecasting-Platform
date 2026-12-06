"""Immutable packages, paired release gates, and transactional rollback."""
import json
from pathlib import Path

import numpy as np

from operations.contract import BASELINE, HORIZON, REGIONS, canonical, digest, validate_package
from operations.storage import connection, verify

POLICY = json.loads(Path(__file__).with_name("policy.json").read_text())


def load_package(db, model_id, contract):
    if model_id == BASELINE:
        return None, contract["base_sha256"]
    stored = db.execute("SELECT * FROM candidates WHERE model_id=?", (model_id,)).fetchone()
    if stored is None:
        raise ValueError(f"Unknown candidate {model_id}.")
    package = json.loads(stored["package"])
    if digest(package) != stored["checksum"]:
        raise ValueError("Candidate checksum mismatch.")
    validate_package(package, contract)
    return package, stored["checksum"]


def register(path, contract, package):
    validate_package(package, contract)
    model_id = package["model_id"]
    checksum = digest(package)
    with connection(path, write=True) as db:
        verify(db, contract, package["scope"])
        db.execute("INSERT OR IGNORE INTO candidates VALUES(?,?,?)",
                   (model_id, checksum, canonical(package)))
        _, stored = load_package(db, model_id, contract)
        if stored != checksum:
            raise ValueError("Model ID is already assigned to a different artifact.")
    return checksum


def error_metrics(actual, predicted):
    error = np.asarray(predicted, dtype=float) - actual
    volume = float(np.sum(actual))
    return dict(
        observations=actual.size, volume=volume,
        wape=100 * float(np.abs(error).sum()) / volume if volume else None,
        mae=float(np.abs(error).mean()),
        bias=100 * float(error.sum()) / volume if volume else None,
    )


def paired_gain(actual, active, candidate):
    """Moving blocks over chronological nonoverlapping origins, seed fixed."""
    rng = np.random.default_rng(42)
    count = len(actual)
    block = min(3, count)
    starts = rng.integers(0, count - block + 1, (1000, (count + block - 1) // block))
    draws = (starts[:, :, None] + np.arange(block)).reshape(1000, -1)[:, :count]
    per_origin = (np.abs(active - actual) - np.abs(candidate - actual)).sum(axis=(1, 2))
    volume = actual.sum(axis=(1, 2))[draws].sum(axis=1)
    valid = volume > 0
    if not valid.any():
        return None
    gains = 100 * per_origin[draws[valid]].sum(axis=1) / volume[valid]
    return np.quantile(gains, [.025, .975]).tolist()


def evaluate(actual, incumbent, candidate, active_ms, candidate_ms):
    a, b, c = (np.asarray(array, dtype=float) for array in (actual, incumbent, candidate))
    if a.ndim != 3 or a.shape[1:] != (HORIZON, REGIONS) or any(
        array.shape != a.shape or not np.isfinite(array).all() or (array < 0).any()
        for array in (a, b, c)
    ) or a.sum() <= 0 or a[:, 0].sum() <= 0:
        raise ValueError("Evaluation requires paired 48-step forecasts and positive label volume.")
    latencies = np.asarray([active_ms, candidate_ms], dtype=float)
    if latencies.ndim != 2 or latencies.shape[1] == 0 or not np.isfinite(latencies).all() or (latencies <= 0).any():
        raise ValueError("Evaluation requires paired positive latency samples.")
    overall = error_metrics(a, b), error_metrics(a, c)
    first = error_metrics(a[:, 0], b[:, 0]), error_metrics(a[:, 0], c[:, 0])
    regions = [
        dict(region=r, active=error_metrics(a[:, :, r], b[:, :, r]),
             candidate=error_metrics(a[:, :, r], c[:, :, r]))
        for r in range(REGIONS)
    ]
    return dict(origins=len(a), active=overall[0], candidate=overall[1],
                active_first=first[0], candidate_first=first[1],
                paired_gain_95ci=paired_gain(a, b, c), regions=regions,
                latency_samples=latencies.shape[1],
                active_p95_ms=float(np.quantile(latencies[0], .95)),
                candidate_p95_ms=float(np.quantile(latencies[1], .95)))


def reasons(metrics, compatible_evidence):
    p = POLICY
    failures = []
    if not compatible_evidence:
        failures.append("Evaluation lacks eligible complete out-of-sample evidence for this release scope.")
    if metrics["origins"] < p["minimum_origins"]:
        failures.append("Too few independent forecast origins.")
    if metrics["active"]["wape"] - metrics["candidate"]["wape"] < p["minimum_wape_gain_pp"]:
        failures.append("Overall WAPE gain is below the promotion threshold.")
    if metrics["paired_gain_95ci"][0] <= p["minimum_paired_gain_lower_pp"]:
        failures.append("Paired WAPE gain interval includes no improvement.")
    if metrics["candidate_first"]["wape"] - metrics["active_first"]["wape"] > p["maximum_first_step_regression_pp"]:
        failures.append("First-step WAPE regresses beyond the allowed margin.")
    for row in metrics["regions"]:
        old, new = row["active"], row["candidate"]
        important = old["volume"] >= p["important_region_minimum_volume_share"] * metrics["active"]["volume"]
        if important and new["wape"] - old["wape"] > p["maximum_important_region_regression_pp"]:
            failures.append(f"Region {row['region']} regresses beyond the allowed WAPE margin.")
    if (metrics["latency_samples"] < p["minimum_paired_latency_measurements"]
        or metrics["candidate_p95_ms"] > min(p["maximum_p95_latency_ms"],
                                            p["maximum_p95_latency_ratio"] * metrics["active_p95_ms"])):
        failures.append("Candidate did not pass the held-out latency gate.")
    return failures


def release(path, contract, model_id, evaluated_active, evaluated_checksum, metrics, evidence):
    with connection(path, write=True) as db:
        meta = verify(db, contract)
        current = db.execute("SELECT active,previous FROM releases").fetchone()
        if current["active"] != evaluated_active or model_id == evaluated_active:
            raise ValueError("Active model changed or is already this candidate. Re-evaluate against the incumbent.")
        package, checksum = load_package(db, model_id, contract)
        if package is None or checksum != evaluated_checksum:
            raise ValueError("Release evaluation does not match the registered candidate.")
        compatible = (evidence["complete_label_fraction"] >= POLICY["minimum_complete_label_fraction"]
                      and (meta["scope"] == "fixture" and evidence["kind"] == "synthetic_fixture"
                           or meta["scope"] == "historical" and evidence["kind"] == "untouched_later"))
        failures = reasons(metrics, compatible)
        action = "rejected" if failures else "promoted"
        details = dict(reasons=failures or ["Passed all promotion gates."],
                       evidence=evidence, metrics=metrics, compared_with=evaluated_active,
                       candidate_sha256=checksum, policy=POLICY)
        if action == "promoted":
            db.execute("UPDATE releases SET active=?, previous=?", (model_id, evaluated_active))
        db.execute("INSERT INTO decisions(model_id,action,details) VALUES(?,?,?)",
                   (model_id, action, canonical(details)))
        return dict(action=action, model_id=model_id, **details)


def rollback(path, contract):
    with connection(path, write=True) as db:
        verify(db, contract)
        current = db.execute("SELECT active,previous FROM releases").fetchone()
        if current["previous"] is None:
            raise ValueError("No previous known-good release.")
        load_package(db, current["previous"], contract)
        # A rolled-back model is no longer considered known-good.
        db.execute("UPDATE releases SET active=?, previous=NULL", (current["previous"],))
        db.execute("INSERT INTO decisions(model_id,action,details) VALUES(?,?,?)",
                   (current["previous"], "rollback", canonical(dict(
                       reasons=["Restored the previous known-good model."], replaced=current["active"]))))
    return current["previous"]


def status(db, contract):
    release_row = dict(db.execute("SELECT active,previous FROM releases").fetchone())
    _, release_row["active_sha256"] = load_package(db, release_row["active"], contract)
    release_row["candidates"] = [dict(row) for row in db.execute(
        "SELECT model_id,checksum FROM candidates ORDER BY model_id")]
    for key, predicate in (("last_decision", ""), ("latest_evaluation", "WHERE action IN ('promoted','rejected')")):
        row = db.execute(f"SELECT * FROM decisions {predicate} ORDER BY id DESC LIMIT 1").fetchone()
        release_row[key] = dict(row, details=json.loads(row["details"])) if row else None
    return release_row
