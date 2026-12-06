"""Run the fixture against the ordinary FastAPI routes and record the evidence."""
import os
from unittest.mock import patch

from fastapi.testclient import TestClient

from operations.cli import demo
from operations.contract import BASELINE, digest
from operations.replay import forecast_result
from operations.storage import connection
from service import InputError


def verify_demo(db, store):
    from main import app

    calls = []

    def issue_through_api(path, store, forecast_id, origin, horizon):
        payload = dict(datetime=origin, horizon=horizon, mode="historical_replay", forecast_id=forecast_id)
        # A new application lifespan on each checkpoint exercises persisted state.
        with TestClient(app) as client:
            batch = client.post("/predict/batch", json=payload)
            if batch.status_code == 422:
                calls.append(dict(forecast_id=forecast_id, endpoint="/predict/batch", status=422,
                                  detail=batch.json()["detail"]))
                raise InputError(batch.json()["detail"])
            batch.raise_for_status()
            single = client.post("/predict", json={**payload, "region": 7})
            single.raise_for_status()
        both, one = batch.json(), single.json()
        recorded = forecast_result(path, store.release_contract, forecast_id)["forecast"]
        provenance = recorded["provenance"]
        if both["provenance"] != provenance or one["metadata"]["provenance"] != provenance:
            raise RuntimeError("Ordinary endpoints returned different forecast provenance.")
        expected = [[round(step[r], 2) for step in recorded["predictions"]] for r in range(30)]
        returned = [[p["prediction"] for p in row["forecast"]] for row in both["forecasts"]]
        if returned != expected or one["forecast"] != both["forecasts"][7]["forecast"]:
            raise RuntimeError("Ordinary endpoints returned different forecast values.")
        with connection(path) as ledger:
            row = ledger.execute("SELECT package FROM candidates WHERE model_id=?", (provenance["model_id"],)).fetchone()
        if row:
            import json
            checksum = digest(json.loads(row["package"]))
        else:
            checksum = store.release_contract["base_sha256"]
        if checksum != provenance["artifact_sha256"]:
            raise RuntimeError("Forecast artifact checksum differs from the registered artifact.")
        calls.append(dict(forecast_id=forecast_id, endpoints=["/predict/batch", "/predict"], status=200,
                          origin=recorded["origin"], model_id=provenance["model_id"], artifact_sha256=checksum,
                          history_sha256=provenance["history_sha256"], predictions_sha256=digest(returned),
                          sample_region=7, predictions=expected[7]))
        return recorded

    with patch.dict(os.environ, {"URBANFLOW_REPLAY_DB": str(db)}):
        result = demo(db, store, issue_forecast=issue_through_api)
    checkpoints = {call["forecast_id"]: call for call in calls}
    switched = [call for call in calls if call["forecast_id"] == "switched"]
    if (checkpoints["after-rejection"]["model_id"] != BASELINE
        or checkpoints["rolled-back"]["model_id"] != BASELINE or switched[0] != switched[1]
        or switched[0]["predictions_sha256"] == checkpoints["rolled-back"]["predictions_sha256"]):
        raise RuntimeError("Rejection, promotion, rollback, or restarted forecast evidence was inconsistent.")
    return dict(**result, http_verification=dict(application_lifespans=len(calls), calls=calls))
