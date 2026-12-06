"""Measure a candidate against the current active model off the request path."""
import json
from time import perf_counter_ns

import numpy as np
import pandas as pd

from ml.advanced.core import HISTORY
from operations.contract import HORIZON, apply_package, digest
from operations.registry import POLICY, evaluate, load_package, release
from operations.replay import as_of, context, counts, instant
from operations.storage import connection, verify
from service import STEP, timestamp


def evaluate_release(path, store, model_id, plan):
    origins = pd.DatetimeIndex([timestamp(value) for value in plan["origins"]])
    if len(origins) < 2 or (origins[1:] - origins[:-1] < HORIZON*STEP).any():
        raise ValueError("Gate origins must be unique, chronological and nonoverlapping.")
    scope = plan["kind"]
    with connection(path) as db:
        meta = verify(db, store.release_contract)
        active = db.execute("SELECT active FROM releases").fetchone()[0]
        incumbent, _ = load_package(db, active, store.release_contract)
        candidate, checksum = load_package(db, model_id, store.release_contract)
        if candidate is None:
            raise ValueError("Choose a registered challenger.")
        if origins[0] < store.cutoff or any(
            package and origins[0] < instant(package["run"]["fit_end_exclusive"])
            for package in (incumbent, candidate)
        ):
            raise ValueError("Gate origins must follow both models' training cutoffs.")
        if scope == "synthetic_fixture":
            if meta["scope"] != "fixture":
                raise ValueError("Synthetic evidence is confined to a fixture ledger.")
            histories = [store.wide.loc[origin-HISTORY*STEP:origin-STEP].to_numpy() for origin in origins]
            labels = None
            fingerprint = dict(panel=store.baseline_checksums["inference_observations.parquet"],
                               generator="round(v4 prediction + 8)")
        else:
            if scope != "untouched_later" or not plan.get("source") or not plan.get("frozen_protocol"):
                raise ValueError("Later holdouts require source provenance and a frozen protocol reference.")
            archived_end = timestamp(store.evaluation["windows"]["june_primary"]["origins"][-1])+HORIZON*STEP
            if origins[0] < archived_end or origins[0] <= store.wide.index[-1]:
                raise ValueError("The archived June observation period is spent.")
            if not meta["clock"]:
                raise ValueError("Advance the replay clock to the held-out label finalization time.")
            clock = instant(meta["clock"])
            history_rows = [context(db, origin, origin) for origin in origins]
            histories = [counts(rows) for rows in history_rows]
            rows = [as_of(db, origin, origin+HORIZON*STEP, clock) for origin in origins]
            label_fraction = sum(map(len, rows))/(len(origins)*HORIZON)
            if label_fraction < POLICY["minimum_complete_label_fraction"]:
                raise ValueError("Release evaluation requires all held-out label bins to be finalized.")
            sources = {row["source_provenance"] for window in (*history_rows, *rows) for row in window}
            for text in sources:
                source = json.loads(text)
                if (not source or source.get("availability") != "source_seals"
                    or source.get("target") != store.release_contract["target"]
                    or source.get("geography_sha256") != store.release_contract["geography_sha256"]):
                    raise ValueError("Later evaluation requires compatible coordinate inputs and source availability logs.")
            labels = np.stack([counts(value) for value in rows])
            fingerprint = dict(history=digest([[tuple(r) for r in h] for h in history_rows]),
                               labels=digest([[tuple(r) for r in window] for window in rows]))

    # Warm both inference paths, then alternate their order to reduce timing bias.
    def run(history, origin, package):
        started = perf_counter_ns()
        values = apply_package(store.forecast_context(history, origin, HORIZON), package, origin)
        return values, (perf_counter_ns()-started)/1e6

    for package in (incumbent, candidate):
        run(histories[0], origins[0], package)
    old, new, old_ms, new_ms = [], [], [], []
    for i, (history, origin) in enumerate(zip(histories, origins)):
        if i % 2:
            after, after_ms = run(history, origin, candidate)
            before, before_ms = run(history, origin, incumbent)
        else:
            before, before_ms = run(history, origin, incumbent)
            after, after_ms = run(history, origin, candidate)
        old.append(before)
        new.append(after)
        old_ms.append(before_ms)
        new_ms.append(after_ms)
    if labels is None:
        if incumbent is None:
            reference = np.stack(old)
        else:
            reference = np.stack([store.forecast_context(history, origin, HORIZON)
                                  for history, origin in zip(histories, origins)])
        labels = np.rint(reference + 8)
    metrics = evaluate(labels, old, new, old_ms, new_ms)
    provenance = dict(
        kind=scope, start=origins[0].isoformat(), end_exclusive=(origins[-1]+HORIZON*STEP).isoformat(),
        origins=[origin.isoformat() for origin in origins], data_fingerprint=digest(fingerprint),
        data=fingerprint, complete_label_fraction=1.0, source=plan.get("source"),
        frozen_protocol=plan.get("frozen_protocol"),
    )
    return release(path, store.release_contract, model_id, active, checksum, metrics, provenance)
