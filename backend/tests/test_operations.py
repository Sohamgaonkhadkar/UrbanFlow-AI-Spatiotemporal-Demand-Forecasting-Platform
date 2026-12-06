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
