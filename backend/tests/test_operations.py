import numpy as np
import pytest
from fastapi.testclient import TestClient
from xgboost import DMatrix, train

from main import app
from ml.advanced.core import HISTORY
from operations.cli import BUNDLE, DEMO_ORIGIN, panel_batches
from operations.contract import BASELINE, apply_package
from operations.direct import FEATURES, matrix, predict
from operations.registry import evaluate, register, release, rollback
from operations.replay import advance, forecast_result, ingest, issue, monitoring
from operations.storage import initialize
from service import InputError, STEP, Store, timestamp


@pytest.fixture(scope="module")
def store():
    return Store(BUNDLE)


def test_as_of_cutoff_delayed_labels_recovery_and_restarted_issue(tmp_path, store):
    db = tmp_path/"replay.sqlite"
    contract = store.release_contract
    initialize(db, contract, "historical")
    origin = timestamp(DEMO_ORIGIN)
    start, end = origin-HISTORY*STEP, origin+8*STEP
    assert panel_batches(db, store, start, end, delayed=origin+STEP) == HISTORY+8
    advance(db, contract, origin.isoformat())
    forecast = issue(db, store, "before-labels", origin.isoformat(), 4)
    assert forecast["provenance"]["history_event_end"] == (origin-STEP).isoformat()
    assert forecast_result(db, contract, "before-labels")["evaluation"]["label_fraction"] == 0
    # Retry an ingestion and a forecast after reopening the ledger.
    initialize(db, contract, "historical")
    assert panel_batches(db, store, start, end, delayed=origin+STEP) == HISTORY+8
    assert issue(db, store, "before-labels", origin.isoformat(), 4) == forecast
    advance(db, contract, (origin+4*STEP).isoformat())
    report = monitoring(db, contract)
    assert report["freshness"]["warning"]
    assert report["missingness"]["missing"] == 1
    assert report["observed_error"]["label_fraction"] == .75
    assert report["observed_error"]["metrics"] is None
    with pytest.raises(InputError, match="1535/1536"):
        issue(db, store, "blocked", (origin+4*STEP).isoformat(), 4)
    advance(db, contract, (origin+5*STEP).isoformat())
    assert monitoring(db, contract)["observed_error"]["metrics"]["observations"] == 120
    assert issue(db, store, "recovered", (origin+5*STEP).isoformat(), 1)
    with pytest.raises(ValueError, match="backward"):
        advance(db, contract, origin.isoformat())
    assert issue(db, store, "before-labels", origin.isoformat(), 4) == forecast


def test_ingest_is_atomic_and_preserves_true_zeros(tmp_path, store):
    db = tmp_path/"replay.sqlite"
    contract = store.release_contract
    initialize(db, contract, "historical")
    origin = timestamp(DEMO_ORIGIN)
    row = dict(event_time=origin.isoformat(), available_at=(origin+STEP).isoformat(), counts=[0]*30)
    assert ingest(db, contract, "one", [row])
    assert not ingest(db, contract, "one", [row])
    second = dict(row, event_time=(origin-STEP).isoformat())
    with pytest.raises(ValueError, match="Conflicting"):
        ingest(db, contract, "other", [second, dict(row, counts=[1]*30)])
    assert ingest(db, contract, "other", [dict(second, counts=[1]*30)])
    advance(db, contract, (origin+2*STEP).isoformat())
    with pytest.raises(ValueError, match="earlier than"):
        ingest(db, contract, "too-late-to-backdate", [dict(row, event_time=(origin-2*STEP).isoformat())])


def test_hosted_replay_serves_recorded_evidence_without_a_writable_ledger(monkeypatch, tmp_path):
    from app import app as hosted_app

    ledger = tmp_path / "unused.sqlite"
    monkeypatch.setenv("URBANFLOW_REPLAY_DB", str(ledger))
    with TestClient(hosted_app) as client:
        report = client.get("/api/operations")
        assert report.status_code == 200
        body = report.json()
        assert body["source"] == "recorded_demo"
        assert body["scope"] == "fixture"
        assert body["registry"]["active"] == BASELINE
        assert body["registry"]["last_decision"]["action"] == "rollback"
        recording = body["recorded_run"]
        assert recording["decisions"]["fixture_bad"]["action"] == "rejected"
        assert recording["decisions"]["fixture_calibrated"]["action"] == "promoted"
        assert recording["delayed"]["missingness"]["missing"] == 1
        write = client.post("/api/operations/forecasts", json={"forecast_id": "new", "origin": DEMO_ORIGIN})
        assert write.status_code == 405
        replay_request = {"forecast_id": "new", "datetime": DEMO_ORIGIN, "mode": "historical_replay"}
        assert client.post("/api/predict", json=dict(replay_request, region=0)).status_code == 405
        assert client.post("/api/predict/batch", json=replay_request).status_code == 405
        assert client.get("/api/model/info").json()["candidate_id"] == BASELINE
    assert not ledger.exists()


def test_direct_artifact_online_parity_rejection_and_rollback(tmp_path, monkeypatch, store):
    db = tmp_path/"fixture.sqlite"
    contract = store.release_contract
    initialize(db, contract, "fixture")
    origin = timestamp(DEMO_ORIGIN)
    panel_batches(db, store, origin-HISTORY*STEP, origin+STEP)
    advance(db, contract, origin.isoformat())
    history = store.wide.loc[origin-HISTORY*STEP:origin-STEP].to_numpy()
    v4 = store.forecast_context(history, origin, 48)
    xgb = train({"objective":"reg:absoluteerror", "nthread":1},
                DMatrix(matrix(v4[None], [origin]), label=np.full(v4.size, 8.),
                        feature_names=list(FEATURES)), num_boost_round=2)
    package = dict(model_id="fixture_direct", type="v4_direct_residual", scope="fixture", contract=contract,
                   correction_features=list(FEATURES), shrinkage=.5,
                   booster=bytes(xgb.save_raw(raw_format="json")).decode(),
                   run={"run_id":"fixture", "fit_end_exclusive":(origin-STEP).isoformat()})
    checksum = register(db, contract, package)
    assert register(db, contract, package) == checksum
    with pytest.raises(ValueError, match="different artifact"):
        register(db, contract, dict(package, run={**package["run"], "run_id":"other"}))
    offline = predict(v4[None], [origin], xgb, .5)[0]
    np.testing.assert_array_equal(offline, apply_package(v4, package, origin))
    labels = np.tile(np.rint(offline)+1, (30, 1, 1))
    before = np.tile(v4, (30, 1, 1))
    bad = evaluate(labels, before, np.maximum(0, before-4), [100]*30, [100]*30)
    evidence = dict(kind="synthetic_fixture", complete_label_fraction=1.0)
    assert release(db, contract, package["model_id"], BASELINE, checksum, bad, evidence)["action"] == "rejected"
    result = evaluate(labels, before, np.tile(offline, (30, 1, 1)), [100]*30, [100]*30)
    assert release(db, contract, package["model_id"], BASELINE, checksum, result, evidence)["action"] == "promoted"

    monkeypatch.setenv("URBANFLOW_REPLAY_DB", str(db))
    with TestClient(app) as client:
        params = {"forecast_id":"online", "origin":origin.isoformat(), "horizon":48}
        response = client.post("/operations/forecasts", json=params)
        assert response.status_code == 200, response.text
        assert response.json()["provenance"]["artifact_sha256"] == checksum
        np.testing.assert_allclose(response.json()["predictions"], offline, atol=1e-6, rtol=0)
        four = client.post("/operations/forecasts", json={**params, "forecast_id":"short", "horizon":4})
        np.testing.assert_allclose(four.json()["predictions"], offline[:4], atol=1e-6, rtol=0)
        assert rollback(db, contract) == BASELINE
        restored = client.post("/operations/forecasts", json={**params, "forecast_id":"after-rollback"})
        np.testing.assert_allclose(restored.json()["predictions"], v4, atol=1e-6, rtol=0)
        assert client.get("/operations").json()["registry"]["active"] == BASELINE
        assert client.get("/operations/forecasts/online").json()["forecast"] == response.json()
        assert client.post("/operations/forecasts", json=params).json() == response.json()


def test_completed_trip_availability_and_duplicate_outcomes(tmp_path, monkeypatch, store):
    import json
    from pathlib import Path

    db = tmp_path/"trip-availability.sqlite"
    contract = store.release_contract
    initialize(db, contract, "historical")
    origin = timestamp(DEMO_ORIGIN)
    panel_batches(db, store, origin-HISTORY*STEP, origin)
    batch = json.loads((Path(__file__).parent/"fixtures/trip_availability.json").read_text())
    assert ingest(db, contract, batch["batch_id"], batch["bins"], batch["source"])
    advance(db, contract, origin.isoformat())
    monkeypatch.setenv("URBANFLOW_REPLAY_DB", str(db))
    first_params = dict(region=0, datetime=origin.isoformat(), horizon=1,
                        mode="historical_replay", forecast_id="trip-outcome")
    with TestClient(app) as client:
        first = client.post("/predict", json=first_params)
        assert first.status_code == 200
        assert forecast_result(db, contract, "trip-outcome")["evaluation"]["label_fraction"] == 0
        # Trip picked up at 12:07. It is still in flight at the second origin, 12:15.
        issue_time = origin+STEP
        advance(db, contract, issue_time.isoformat())
        delayed = client.post("/predict", json={**first_params, "datetime":issue_time.isoformat(),
                                                "forecast_id":"trip-in-flight"})
        assert delayed.status_code == 422
        assert "1535/1536" in delayed.json()["detail"]
        assert forecast_result(db, contract, "trip-outcome")["evaluation"]["metrics"] is None
        advance(db, contract, (origin+2*STEP).isoformat())
        scored_once = forecast_result(db, contract, "trip-outcome")
        assert scored_once["evaluation"]["metrics"]["observations"] == 30
        assert scored_once["evaluation"]["metrics"]["volume"] == 1
        assert not ingest(db, contract, batch["batch_id"], batch["bins"], batch["source"])
        assert not ingest(db, contract, "same-labels-different-batch", batch["bins"], batch["source"])
        assert forecast_result(db, contract, "trip-outcome") == scored_once
        assert client.post("/predict", json=first_params).json() == first.json()


def test_ordinary_replay_uses_registered_model_and_persists_across_lifespans(tmp_path, monkeypatch, store):
    from operations.contract import digest

    db = tmp_path/"ordinary.sqlite"
    contract = store.release_contract
    initialize(db, contract, "fixture")
    origin = timestamp(DEMO_ORIGIN)
    panel_batches(db, store, origin-HISTORY*STEP, origin)
    advance(db, contract, origin.isoformat())
    monkeypatch.setenv("URBANFLOW_REPLAY_DB", str(db))
    package = dict(model_id="fixture_offset", contract=contract, scope="fixture", type="v4_additive",
                   run=dict(run_id="endpoint-test", fit_end_exclusive=(origin-STEP).isoformat()),
                   offsets=np.full((48, 30), 8.).tolist())
    checksum = register(db, contract, package)
    assert checksum == digest(package)
    base = store.forecast_context(store.wide.loc[origin-HISTORY*STEP:origin-STEP].to_numpy(), origin, 48)
    labels = np.tile(base+8, (30, 1, 1))
    evidence = dict(kind="synthetic_fixture", complete_label_fraction=1.0)
    params = dict(datetime=origin.isoformat(), horizon=4, mode="historical_replay")

    def request_pair(forecast_id, model_id, artifact, expected):
        with TestClient(app) as client:
            many = client.post("/predict/batch", json={**params, "forecast_id":forecast_id})
            one = client.post("/predict", json={**params, "forecast_id":forecast_id, "region":7})
            assert many.status_code == one.status_code == 200
            many, one = many.json(), one.json()
            assert many["provenance"] == one["metadata"]["provenance"]
            assert many["provenance"]["model_id"] == model_id
            assert many["provenance"]["artifact_sha256"] == artifact
            assert many["forecasts"][7]["forecast"] == one["forecast"]
            assert [[point["prediction"] for point in row["forecast"]] for row in many["forecasts"]] == [
                [round(float(value), 2) for value in row] for row in expected[:4].T]
            return many, one

    frozen = contract["base_sha256"]
    request_pair("before", BASELINE, frozen, base)
    incumbent = np.tile(base, (30, 1, 1))
    control = dict(package, model_id="fixture_negative", offsets=np.full((48, 30), -8.).tolist())
    control_hash = register(db, contract, control)
    rejected = evaluate(labels, incumbent, apply_package(incumbent, control), [100]*30, [100]*30)
    assert release(db, contract, control["model_id"], BASELINE, control_hash, rejected, evidence)["action"] == "rejected"
    request_pair("after-rejection", BASELINE, frozen, base)
    accepted = evaluate(labels, incumbent, labels, [100]*30, [100]*30)
    assert release(db, contract, package["model_id"], BASELINE, checksum, accepted, evidence)["action"] == "promoted"
    saved = request_pair("promoted", package["model_id"], checksum, base+8)
    request_pair("after-restart", package["model_id"], checksum, base+8)
    assert rollback(db, contract) == BASELINE
    request_pair("after-rollback", BASELINE, frozen, base)
    assert request_pair("promoted", package["model_id"], checksum, base+8) == saved
