"""Re-run the frozen June v4 and experimental weather inference on all sealed origins."""
import argparse
import json
from pathlib import Path
from time import perf_counter_ns

import numpy as np
import pandas as pd

from ml.advanced.core import HISTORY, FeatureConfig, histories, make_features
from operations.cli import BUNDLE
from operations.contract import HORIZON, REGIONS, TZ
from operations.registry import error_metrics
from service import STEP, Store


def weekly(values, times, positions):
    history = histories(values, positions)
    config = FeatureConfig(calendar=False)
    paths = []
    for k in range(HORIZON):
        target = times[positions] + k*STEP
        features = make_features(history, target, list(range(REGIONS)), config, np.ones(REGIONS), age=k)
        paths.append(features.clock_day_7.to_numpy().reshape(len(positions), REGIONS))
    return np.stack(paths, axis=1)


def summary(actual, prediction):
    return dict(first=error_metrics(actual[:, 0], prediction[:, 0]),
                cumulative_12h=error_metrics(actual, prediction),
                at_lead=[dict(lead=k+1, **error_metrics(actual[:, k], prediction[:, k]))
                         for k in range(HORIZON)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=BUNDLE)
    parser.add_argument("--v4-evidence", type=Path, required=True)
    parser.add_argument("--weather-evidence", type=Path, required=True)
    args = parser.parse_args()
    store = Store(args.bundle)
    ledger = store.evaluation["windows"]["june_primary"]
    origins = pd.DatetimeIndex(pd.to_datetime(ledger["origins"], utc=True)).tz_convert(TZ)
    times = store.wide.index
    positions = times.get_indexer(origins)
    values = store.wide.to_numpy(dtype=np.float32)
    with np.load(args.v4_evidence, allow_pickle=False) as v4, np.load(args.weather_evidence, allow_pickle=False) as weather:
        actual = np.stack([values[i:i+HORIZON] for i in positions])
        np.testing.assert_array_equal(v4["actual"], actual)
        np.testing.assert_array_equal(weather["actual"], actual)
        results = {}
        for tag, (implementation, evidence) in {
            "v4": (store.model.forecast, v4["calendar_feedback"]),
            "seasonal_weekly": (weekly, v4["seasonal_weekly"]),
            "weather": (store.weather_model.forecast, weather["weather"]),
        }.items():
            clock = perf_counter_ns()
            predictions = implementation(values, times, positions)
            ms = (perf_counter_ns() - clock)/1e6
            np.testing.assert_allclose(predictions, evidence, rtol=1e-6, atol=1e-4)
            latency_samples = []
            for origin in origins[::2]:
                start = perf_counter_ns()
                if tag == "seasonal_weekly":
                    history = store.wide.loc[origin-HISTORY*STEP:origin-STEP].to_numpy(dtype=np.float32)
                    local_times = pd.date_range(origin-HISTORY*STEP, periods=HISTORY+HORIZON, freq=STEP)
                    weekly(history, local_times, np.array([HISTORY]))
                else:
                    history = store.wide.loc[origin-HISTORY*STEP:origin-STEP].to_numpy(dtype=np.float32)
                    store.forecast_context(history, origin, HORIZON, "baseline" if tag == "v4" else "weather")
                latency_samples.append((perf_counter_ns() - start)/1e6)
            results[tag] = dict(**summary(actual, predictions), archived=summary(actual, evidence),
                                batch_ms_per_origin=ms/len(origins), cold_origin_samples=len(latency_samples),
                                cold_origin_p95_ms=float(np.quantile(latency_samples, .95)),
                                maximum_absolute_parity_error=float(np.max(np.abs(predictions-evidence))))
    print(json.dumps(dict(origins=len(origins), rows=actual.size, results=results), indent=2))


if __name__ == "__main__":
    main()
