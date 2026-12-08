from decimal import Decimal
import sys
from pathlib import Path

from fastapi.testclient import TestClient
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import app
from modern import api


@pytest.fixture(scope="module")
def historical_client():
    with TestClient(app) as client:
        yield client


@pytest.fixture
def preview(historical_client, monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setattr(api, "clock", lambda: pd.Timestamp("2026-12-09T10:15:00-05:00").tz_convert(api.NY))
    return historical_client


def test_current_catalog_and_near_far_forecasts(preview):
    catalog = preview.get("/modern/catalog").json()
    assert len(catalog["zones"]) == 262 and len(catalog["regions"]) == 30
    assert catalog["latest_start_date"] == "2027-06-09"
    assert catalog["latest_eligible_tlc_month"] == "2026-10"
    assert pd.Timestamp(catalog["latest_eligible_tlc_available_at"]) <= pd.Timestamp(catalog["issued_at"])
    for start, steps, lead in [(catalog["earliest_start"], 1, "same_day"), ("2027-06-09T12:00", 48, "6m")]:
        response = preview.post("/modern/predict", json={"datetime": start, "horizon": steps, "level":"zone","location_id":132})
        assert response.status_code == 200, response.text
        result = response.json()
        assert len(result["forecast"]) == steps
        assert result["forecast_start_distance"] == lead
        assert all(p["prediction"] >= 0 for p in result["forecast"])
        assert not result["weather_used"] and not result["uncertainty"]["intervals_available"]
        assert result["independent_release_gate"] == "pending"
        assert all("lower" not in p and "upper" not in p for p in result["forecast"])


def test_batch_forecast_is_coherent_at_every_resolution(preview):
    catalog = preview.get("/modern/catalog").json()
    request = {"datetime":catalog["earliest_start"], "horizon":48}
    batch = preview.post("/modern/predict/batch", json=request).json()
    by_zone = {item["id"]: item for item in catalog["zones"]}
    ids = batch["ids"]
    for step in batch["forecast"]:
        values = {id_: Decimal(str(v)) for id_, v in zip(ids["zones"], step["zones"])}
        for i, region in enumerate(ids["regions"]):
            assert sum(v for id_, v in values.items() if by_zone[id_]["region"] == region) == Decimal(str(step["regions"][i]))
        for i, borough in enumerate(ids["boroughs"]):
            assert sum(v for id_, v in values.items() if by_zone[id_]["borough"] == borough) == Decimal(str(step["boroughs"][i]))
        assert sum(values.values()) == Decimal(str(step["city"]))

    for level, identifier, answer in [("city",None,batch["forecast"][0]["city"]),
                                      ("zone",132,batch["forecast"][0]["zones"][ids["zones"].index(132)]),
                                      ("region",1,batch["forecast"][0]["regions"][0]),
                                      ("borough","Bronx",batch["forecast"][0]["boroughs"][0])]:
        got = preview.post("/modern/predict", json={**request, "level":level, "location_id":identifier}).json()
        assert got["forecast"][0]["prediction"] == answer


def test_future_data_has_zero_effect(preview, monkeypatch):
    model = api.registry()
    month = pd.Period("2026-11", freq="M")
    issue = api.clock()
    request = api.StartRequest(datetime=api.quarter_ceiling(issue).isoformat(), horizon=4)
    initial = model.forecast(request, issue)[2]
    monkeypatch.setitem(model.panels, month, (np.full((672,262), 1e10), np.ones(672)))
    monkeypatch.setitem(model.available, month, issue + pd.Timedelta(seconds=1))
    after = model.forecast(request, issue)[2]
    np.testing.assert_array_equal(initial, after)
    assert month not in model.eligible(issue)


@pytest.mark.parametrize("params", [
    {"datetime":"2026-12-08T10:15"}, {"datetime":"2027-06-10T00:00"}, {"datetime":"2027-03-14T02:15"},
    {"datetime":"2026-12-09T10:16"}, {"horizon":49}, {"level":"zone","location_id":1}, {"weather":True},
])
def test_invalid_requests_fail_with_422(preview, params):
    body = {"datetime":"2026-12-09T10:15","horizon":1,"level":"city",**params}
    assert preview.post("/modern/predict",json=body).status_code == 422


def test_historical_forecast_identical_and_modern_hidden_in_production(preview, monkeypatch):
    body = {"region":7,"datetime":"2016-06-15T12:00:00-04:00","horizon":48}
    before = preview.post("/predict",json=body).json()
    assert before["metadata"]["provenance"]["model_id"] == "v4_calendar_feedback"
    _ = preview.get("/modern/catalog")
    monkeypatch.setenv("URBANFLOW_MODERN_EXPERIMENT", "1")
    monkeypatch.setenv("VERCEL_ENV", "production")
    assert preview.get("/modern/catalog").status_code == 404
    assert preview.post("/predict",json=body).json() == before
