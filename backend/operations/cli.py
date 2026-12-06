"""Run the local UrbanFlow historical replay ledger and release process."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ml.advanced.core import HISTORY
from operations.contract import HORIZON, digest
from operations.registry import register, rollback
from operations.replay import advance, export_training, forecast_result, ingest, issue, monitoring
from operations.reporting import operations_report
from operations.storage import initialize
from operations.validation import evaluate_release
from service import InputError, STEP, Store, timestamp

BUNDLE = Path(__file__).resolve().parents[1] / "bundle"
DEMO_ORIGIN = "2016-06-03T12:00:00-04:00"


def panel_batches(path, store, start, end, delayed=None):
    """Stage real sealed counts with simulated availability, one batch per NY day."""
    start, end = timestamp(start), timestamp(end)
    panel = store.wide.loc[start:end-STEP]
    if start >= end or panel.empty or panel.index[0] != start or panel.index[-1] != end-STEP:
        raise ValueError("The selected panel window is unavailable.")
    for day, group in panel.groupby(panel.index.date):
        bins = []
        for event, row in group.iterrows():
            available = event + STEP
            if event == delayed:
                available += 3*STEP
            bins.append(dict(event_time=event.isoformat(), available_at=available.isoformat(),
                             counts=row.astype(int).tolist()))
        source = dict(panel_sha256=store.baseline_checksums["inference_observations.parquet"],
                      availability="simulated at bin close with optional delay")
        ingest(path, store.release_contract, f"panel-{day}-{bins[0]['event_time']}", bins, source)
    return len(panel)


def demo(path, store, issue_forecast=issue):
    """Exercise real historical replay and isolated synthetic model release cases."""
    contract = store.release_contract
    initialize(path, contract, "fixture")
    origin = timestamp(DEMO_ORIGIN)
    delay = origin + 8*STEP
    staged = panel_batches(path, store, origin-HISTORY*STEP, origin+48*STEP, delayed=delay)
    panel_batches(path, store, origin-HISTORY*STEP, origin+48*STEP, delayed=delay)
    advance(path, contract, origin.isoformat())
    first = issue_forecast(path, store, "normal", origin.isoformat(), 4)
    pending = forecast_result(path, contract, "normal")["evaluation"]
    advance(path, contract, (origin+4*STEP).isoformat())
    scored = forecast_result(path, contract, "normal")["evaluation"]
    advance(path, contract, (delay+2*STEP).isoformat())
    late_status = monitoring(path, contract)
    try:
        issue_forecast(path, store, "delayed", (delay+2*STEP).isoformat(), 4)
    except InputError as exc:
        late_refusal = str(exc)
    else:
        raise RuntimeError("Forecast unexpectedly used a late bin.")
    recovered = delay+4*STEP
    advance(path, contract, recovered.isoformat())
    issue_forecast(path, store, "recovered", recovered.isoformat(), 4)

    # Fit fixture offsets on earlier synthetic residuals, then gate at disjoint origins.
    fit_origins = [origin + k*pd.Timedelta(hours=13) for k in range(3)]
    residuals = []
    for value in fit_origins:
        history = store.wide.loc[value-HISTORY*STEP:value-STEP].to_numpy()
        prediction = store.forecast_context(history, value, HORIZON)
        residuals.append(np.rint(prediction+8)-prediction)
    offsets = np.median(residuals, axis=0)
    run = dict(run_id="fixture_synthetic_residual_v1", fit_end_exclusive=(fit_origins[-1]+48*STEP).isoformat(),
               data_fingerprint=digest([r.tolist() for r in residuals]), evidence="synthetic_fixture",
               implementation="Per-region/lead median of earlier synthetic residuals.")
    plan = dict(kind="synthetic_fixture", origins=pd.date_range(
        "2016-06-06T12:00:00-04:00", periods=30, freq="13h").map(lambda t: t.isoformat()).tolist())
    # The release is evaluated after all its synthetic outcomes are available.
    switched_origin = timestamp(plan["origins"][-1])+48*STEP
    end = switched_origin+STEP
    panel_batches(path, store, switched_origin-HISTORY*STEP, end)
    advance(path, contract, switched_origin.isoformat())
    decisions = {}
    for name, weights in (("fixture_bad", -offsets), ("fixture_calibrated", offsets)):
        package = dict(model_id=name, contract=contract, scope="fixture", type="v4_additive",
                       run=run, offsets=weights.tolist())
        register(path, contract, package)
        result = evaluate_release(path, store, name, plan)
        decisions[name] = dict(action=result["action"], reasons=result["reasons"],
                               metrics={k: result["metrics"][k] for k in
                                        ("active", "candidate", "active_p95_ms", "candidate_p95_ms")})
        if name == "fixture_bad":
            issue_forecast(path, store, "after-rejection", switched_origin.isoformat(), 4)
    if decisions["fixture_bad"]["action"] != "rejected" or decisions["fixture_calibrated"]["action"] != "promoted":
        raise RuntimeError(f"Fixture did not produce the intended release decisions: {decisions}")

    switched = issue_forecast(path, store, "switched", switched_origin.isoformat(), 4)
    restored = rollback(path, contract)
    final = issue_forecast(path, store, "rolled-back", switched_origin.isoformat(), 4)
    if issue_forecast(path, store, "switched", switched_origin.isoformat(), 4) != switched:
        raise RuntimeError("The registry changed an already issued forecast.")
    return dict(staged_bins=staged, initially_scored=pending["metrics"] is not None,
                normal_wape=scored["metrics"]["wape"], normal_model=first["provenance"]["model_id"],
                delayed=dict(freshness=late_status["freshness"], missingness=late_status["missingness"],
                             forecast_blocked=late_refusal),
                decisions=decisions, switched_model=switched["provenance"]["model_id"],
                restored_model=restored, rollback_forecast_model=final["provenance"]["model_id"])


def write_demo_snapshot(path, db, store, result):
    status = operations_report(db, store)
    if status["scope"] != "fixture" or status["registry"]["last_decision"]["action"] != "rollback":
        raise ValueError("The hosted snapshot requires a completed fixture replay and rollback.")
    payload = {**status, "source": "recorded_demo", "recorded_run": result}
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, default=BUNDLE)
    actions = parser.add_subparsers(dest="action", required=True)
    init = actions.add_parser("init")
    init.add_argument("--scope", choices=["historical", "fixture"], default="historical")
    seed = actions.add_parser("stage-panel")
    seed.add_argument("start")
    seed.add_argument("end_exclusive")
    ing = actions.add_parser("ingest")
    ing.add_argument("batch_file", type=Path)
    clock = actions.add_parser("advance")
    clock.add_argument("time")
    fore = actions.add_parser("forecast")
    fore.add_argument("id")
    fore.add_argument("origin")
    fore.add_argument("--horizon", type=int, default=48)
    outcome = actions.add_parser("outcome")
    outcome.add_argument("id")
    scan = actions.add_parser("register")
    scan.add_argument("package", type=Path)
    export = actions.add_parser("export-training")
    export.add_argument("ids", nargs="+")
    gate = actions.add_parser("evaluate")
    gate.add_argument("model_id")
    gate.add_argument("plan", type=Path)
    for name in ("status", "rollback"):
        actions.add_parser(name)
    recorded = actions.add_parser("demo")
    recorded.add_argument("--snapshot", type=Path, help="Write the recorded run for the hosted view.")
    recorded.add_argument("--verify-api", action="store_true", help="Issue demo forecasts through both FastAPI routes.")

    args = parser.parse_args()
    store = Store(args.bundle)
    contract = store.release_contract
    db = args.db
    action = args.action
    try:
        if action == "init":
            initialize(db, contract, args.scope)
            result = {"db": str(db), "scope": args.scope}
        elif action == "stage-panel":
            result = {"bins": panel_batches(db, store, args.start, args.end_exclusive)}
        elif action == "ingest":
            batch = json.loads(args.batch_file.read_text())
            result = {"inserted": ingest(db, contract, batch["batch_id"], batch["bins"], batch.get("source"))}
        elif action == "advance":
            result = {"as_of": advance(db, contract, args.time)}
        elif action == "forecast":
            result = issue(db, store, args.id, args.origin, args.horizon)
        elif action == "outcome":
            result = forecast_result(db, contract, args.id)
        elif action == "register":
            result = {"artifact_sha256": register(db, contract, json.loads(args.package.read_text()))}
        elif action == "export-training":
            result = export_training(db, contract, args.ids)
        elif action == "evaluate":
            result = evaluate_release(db, store, args.model_id, json.loads(args.plan.read_text()))
        elif action == "rollback":
            result = {"active": rollback(db, contract)}
        elif action == "demo":
            if db.exists():
                raise ValueError("Use a fresh demo database. Existing ledgers preserve their run history.")
            if args.verify_api:
                from operations.demo_http import verify_demo
                result = verify_demo(db, store)
            else:
                result = demo(db, store)
            if args.snapshot:
                write_demo_snapshot(args.snapshot, db, store, result)
        else:
            result = monitoring(db, contract)
    except (ValueError, KeyError) as exc:
        parser.exit(2, f"{exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
