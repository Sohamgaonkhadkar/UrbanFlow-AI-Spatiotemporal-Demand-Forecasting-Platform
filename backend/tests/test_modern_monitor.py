import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modern import api, monitor, snapshots


def archive(state, month, identity, available, value=4, exclude=False):
    version = state / "versions" / month / (identity * 64)
    version.mkdir(parents=True)
    rows = pd.Period(month, freq="M").days_in_month * 96
    zone_ids = list(snapshots.ZONE_IDS)
    counts = np.full((rows, len(zone_ids)), value, dtype=np.int32)
    valid = np.full(rows, not exclude, dtype=bool)
    np.savez_compressed(version / "actuals.npz", counts=counts, valid=valid, zone_ids=zone_ids)
    np.savez_compressed(version / "profile.npz", sums=np.full((672, len(zone_ids)), value), n=np.ones(672))
    document = {
        "contract": snapshots.CONTRACT, "month": month, "available_at": available, "zone_ids": zone_ids,
        "source": {"sha256": identity * 64},
        "files": {name: snapshots.digest(version / name) for name in ("actuals.npz", "profile.npz")},
    }
    (version / "manifest.json").write_text(json.dumps(document))
    return version


def test_forecast_is_immutable_and_revised_outcomes_do_not_multiply_counts(tmp_path):
    registry = api.ModernRegistry(api.BUNDLE, tmp_path)
    issued = pd.Timestamp("2027-01-31T10:00:00-05:00")
    artifact = monitor.issue(registry, tmp_path, issued)
    assert artifact["forecast"]["forecast_start"] == "2027-02-01T12:00:00-05:00"
    assert artifact["forecast"]["registry_sha256"] == registry.digest
    original = (tmp_path / "forecasts/2027-01-31.json").read_bytes()
    assert monitor.issue(registry, tmp_path, issued + pd.Timedelta(hours=1)) == artifact

    first = archive(tmp_path, "2027-02", "a", "2027-04-01T12:00:00Z")
    assert monitor.evaluate(tmp_path, pd.Timestamp("2027-03-31T23:59:59Z")) == []
    assert monitor.report(tmp_path)["metrics"] is None
    scored = monitor.evaluate(tmp_path, pd.Timestamp("2027-04-01T13:00:00Z"))
    assert scored[0]["points"] == 48 * 262
    assert scored[0]["actual"] == 48 * 262 * 4
    assert monitor.evaluate(tmp_path, pd.Timestamp("2027-04-02T13:00:00Z")) == scored

    archive(tmp_path, "2027-02", "b", "2027-04-03T12:00:00Z", value=5)
    monitor.evaluate(tmp_path, pd.Timestamp("2027-04-04T13:00:00Z"))
    summary = monitor.report(tmp_path)
    assert summary["scored"] == 1 and summary["metrics"]["points"] == 48 * 262
    assert summary["metrics"]["actual"] == 48 * 262 * 5
    assert len(list((tmp_path / "scores").glob("*/*.json"))) == 2
    assert (tmp_path / "forecasts/2027-01-31.json").read_bytes() == original
    assert first.is_dir()


def test_reserved_outcomes_excluded_and_refresh_gated(tmp_path):
    model = api.ModernRegistry(api.BUNDLE, tmp_path)
    archive(tmp_path, "2027-01", "b", "2027-03-01T12:00:00Z")
    archive(tmp_path, "2027-02", "c", "2027-03-05T12:00:00Z")
    issue = pd.Timestamp("2027-03-05T11:59:00Z").tz_convert(api.NY)
    before = model.catalog(issue)
    since = model.catalog(issue + pd.Timedelta(minutes=2))
    assert before["latest_eligible_tlc_month"] == "2026-10"
    assert since["latest_eligible_tlc_month"] == "2027-02"
    assert before["input_snapshot_sha256"] != since["input_snapshot_sha256"]
    assert before["registry_sha256"] == since["registry_sha256"]
    assert since["independent_release_gate"] == "pending"
    assert pd.Period("2027-01", freq="M") not in snapshots.versions(tmp_path, issue + pd.Timedelta(minutes=2))


def test_tampered_aggregate_rejected_and_empty_report_has_no_accuracy(tmp_path):
    assert monitor.report(tmp_path)["metrics"] is None
    path = archive(tmp_path, "2027-02", "d", "2027-03-05T12:00:00Z")
    (path / "profile.npz").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        api.ModernRegistry(api.BUNDLE, tmp_path).catalog(pd.Timestamp("2027-03-05T12:00:01Z").tz_convert(api.NY))
