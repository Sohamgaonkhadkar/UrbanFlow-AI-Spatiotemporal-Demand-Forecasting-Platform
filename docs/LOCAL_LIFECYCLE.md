# UrbanFlow local historical replay

This runbook covers the published `urbanflow-lifecycle` branch in both repositories. The serving base is `f2c405ba295bd02fb52b4911c8b85123e52ccb31`. The research base is `dcb17f404d0e5d9083b0db21877d54508a28a5a0`. In both repositories, the observed remote default and inspected branch were `main`.

## Setup

Use Python 3.14 and Node 22.12+ or 24. The serving checkout already contains the frozen models and count panel. These examples use POSIX shell and sibling directories named `serving` and `research`. On PowerShell, use the virtual environment's `Scripts\python.exe`, set environment variables with `$env:`, and use `;` as the Python path separator.

```sh
cd serving
python3.14 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
npm --prefix frontend ci
mkdir -p .local-replay
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
export PYTHONPATH=backend
replay() { .venv/bin/python -m operations.cli --db "$1" "${@:2}"; }
```

The `replay` helper uses Bash. The explicit command underneath is `.venv/bin/python -m operations.cli --db PATH COMMAND`. SQLite keeps the count batches, forecast inputs' fingerprints, predictions, candidate packages, and atomic registry history in a single local database. Stop local writers before copying a ledger or use SQLite's backup command.

## Four cases in one demo

```sh
demo="$PWD/.local-replay/demo.sqlite"
replay "$demo" demo
replay "$demo" outcome normal
replay "$demo" outcome switched
replay "$demo" outcome rolled-back
replay "$demo" status
```

Use a fresh database filename for each complete demo. The command first stages 1,584 historical time bins across 30 regions, including the 1,536-bin warmup. It issues the four-step `normal` forecast at June 3, 2016 12:00 New York time, observes that its score is pending, advances the clock, and scores 120 outcomes. A simulated 45-minute delay on the 14:00 event bin causes a freshness warning, a missing-context count, and an explicit forecast refusal. The official historical aggregate supplies the counts. Individual source arrival times are simulated.

The two release candidates are trained on three earlier synthetic residual paths and scored on 30 disjoint, nonoverlapping origins each. Their labels are `round(v4 prediction + 8)`. The intentionally reversed correction fails, the calibrated fixture passes, and a subsequent forecast identifies the active fixture model. Rollback restores v4, and issued forecasts keep their original provenance. Synthetic release scores are engineering checks. The database scope prevents a fixture package from entering the historical registry.

## UI and API

Start FastAPI in the serving root, then Vite in a second terminal:

```sh
URBANFLOW_REPLAY_DB="$PWD/.local-replay/demo.sqlite" \
  .venv/bin/python -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

```sh
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173/#/model` and find **Historical replay operations**. The view identifies the active release, replay clock, latest evaluation window, observed error, and decision. Expand the regional table for the paired release scores. Refresh after changing the ledger. For a different local API port, set `URBANFLOW_DEV_API_TARGET=http://127.0.0.1:PORT` when starting Vite.

```sh
curl -fsS http://127.0.0.1:8000/operations
curl -fsS http://127.0.0.1:8000/operations/forecasts/normal
origin=$(curl -fsS http://127.0.0.1:8000/operations/forecasts/switched \
  | .venv/bin/python -c 'import json,sys; print(json.load(sys.stdin)["forecast"]["origin"])')
curl -fsS http://127.0.0.1:8000/operations/forecasts \
  -H 'Content-Type: application/json' \
  -d "{\"forecast_id\":\"review\",\"origin\":\"$origin\",\"horizon\":4}"
```

The ledger-backed forecast API uses the active replay release and records a request ID, issue and event times, training run, model and input fingerprints, and unrounded predictions. Training, ingestion, clock changes and release decisions run in the local CLI. The existing Forecast Studio, `/predict`, and `/predict/batch` keep their frozen baseline/weather behavior and return artifact provenance for those variants. Keep the replay API on a local or owner-only service.

Docker can build the existing stack with `docker compose build`. To serve the local ledger with the backend image, bind-mount the **directory** containing it so SQLite can access its WAL and shared-memory files:

```sh
docker compose run --rm -p 8000:8000 \
  -v "$PWD/.local-replay:/replay" -e URBANFLOW_REPLAY_DB=/replay/demo.sqlite backend
```

## Publish a recorded demo

The hosted app reads `backend/data/replay_demo.json` from its function bundle. To regenerate the recording, run a fresh demo and export its results from the serving root.

```sh
.venv/bin/python -m operations.cli --db .local-replay/recorded.sqlite \
  demo --snapshot backend/data/replay_demo.json
```

The hosted endpoint exposes the completed fixture run and its outcome checks. Local release and forecast mutations require a writable SQLite ledger. [Hosted architecture](ARCHITECTURE.md)

## Train a candidate from real replay outcomes

The held-out June archive stays intact. This example creates a separate ledger with three overlapping-history but nonoverlapping-label historical origins, uses their completed outcome labels to train a candidate, and leaves v4 active. The candidate's logged fitting scores describe its training sample.

```sh
hist="$PWD/.local-replay/historical.sqlite"
replay "$hist" init
replay "$hist" stage-panel 2016-05-18T12:00:00-04:00 2016-06-05T02:00:00-04:00
for entry in train-a:2016-06-03T12:00:00-04:00 train-b:2016-06-04T01:00:00-04:00 train-c:2016-06-04T14:00:00-04:00; do
  id=${entry%%:*}
  stamp=${entry#*:}
  replay "$hist" advance "$stamp"
  replay "$hist" forecast "$id" "$stamp" > ".local-replay/$id.json"
done
replay "$hist" advance 2016-06-05T02:00:00-04:00
replay "$hist" export-training train-a train-b train-c > .local-replay/training.json
(
  cd ../research
  PYTHONPATH=urbanflow ../serving/.venv/bin/python -m ml.lifecycle.train_replay \
    --export ../serving/.local-replay/training.json \
    --feature-schema ../serving/backend/bundle/feature_schema.json \
    --out ../serving/.local-replay/replay-candidate.json
)
replay "$hist" register .local-replay/replay-candidate.json
replay "$hist" status
```

The export requires three or more complete, distinct, nonoverlapping 48-step forecasts issued by frozen v4. This design preserves the meaning of a residual against the frozen base. In production-sized research, use considerably more independent origins. An error signal can prompt offline training, and neither the signal nor registration advances the release pointer.

## Bring compatible later observations

Research's `ml.lifecycle.prepare_replay` accepts coordinate-bearing trip records and an independent source seal log. See the field specification and raw input command in the research lifecycle report. The serving CLI reads the resulting `{"batch_id":"…","bins":[...]}` file using `replay "$hist" ingest BATCH.json`. An explicit zero is a sealed observation. An omitted bin is unknown. Repeat an identical batch safely. The ledger rejects overlapping conflicting counts and availability that would backdate the replay clock. Stage later arrivals with their actual availability timestamp or load a full staged file before advancing the clock.

Freeze the later evaluation origin list and acquisition procedure before examining labels. Create an evaluation plan JSON with `kind` set to `untouched_later`, chronological `origins` using explicit timezone offsets and at least 12 hours apart, plus `source` and `frozen_protocol` references. Open the complete labels by advancing the ledger to the label-finalization time, then run:

```sh
replay "$hist" evaluate MODEL_ID later-plan.json
replay "$hist" status
replay "$hist" rollback
```

The evaluator rejects June as a release holdout, checks both models' training cutoffs and replays the feature history as available at each origin. The plan's independence and source seals are attestations, so retain auditable source records. Eligibility requires all paired labels and at least 30 independent origins. The fixed local policy requires at least a 0.25 percentage-point cumulative WAPE gain, a positive lower bound on the paired gain interval, at most a 0.25-point first-step regression and at most a 2-point regression for each region contributing at least 1% of observed volume. Candidate p95 model time must be at most 1.25 times the incumbent's and at most 5 seconds with 20 or more paired measurements. At each release, the evaluator records the policy, candidate checksum, data and decision. Rollback restores the previous checked package and requires a fresh evaluation before the rolled-back candidate can take over again.

## Walkthrough for an interview

A completed trip belongs to its pickup quarter and frozen scaler/K-means region. Its dropoff and fare are available only after completion, and its feed arrival can be later still. The input seal supplies when the regional count for that quarter became complete. At 12:00 in the normal demo, the 11:45 bin is the last permitted event time. It can be used because the demo makes its complete count available at 12:00. No rows starting at 12:00 or later reach inference. The model creates ordered v4 features, predicts 30 regions jointly, applies calendar weighting and feeds that blend into the next recursive step. Persisted forecast inputs and the registry checksum show the exact model and data snapshot. At 13:00, all four label bins are visible and the ledger reports cumulative WAPE and regional errors. A delayed bin at a later origin blocks inference, and a replayed complete label can contribute to offline training once the forecast window has closed.

The replay ledger models finalized batches. It does not publish provisional counts or revise sealed historical intervals. The monitoring feature-shift check compares the regional lag-one distribution of mean counts in two 24-hour windows a week apart. It is a simple input diagnostic. Model score and freshness have independent indicators. Serving operations use a single local SQLite database and are intended for a laptop workflow.

## Verification commands

```sh
.venv/bin/python -m pytest -q backend/tests
npm --prefix frontend run typecheck
npm --prefix frontend run build
npm --prefix frontend run test:e2e
```

The browser tests expect a running FastAPI service at the configured development proxy target. Optional Chromium selection is documented by `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH`. See the research lifecycle report for the 55-origin frozen audit and the full aligned April–May experiment commands.
