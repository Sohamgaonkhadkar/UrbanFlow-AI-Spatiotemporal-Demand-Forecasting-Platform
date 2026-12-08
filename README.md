# UrbanFlow · Forecast serving and Model Operations

UrbanFlow forecasts retained NYC Yellow Taxi pickups across 30 fitted regions at 15-minute intervals. The serving system packages a frozen forecasting model, a historical observation panel, an event-time replay ledger and a model registry. The [research repository](https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/tree/main) contains the data processing, chronological experiments, mathematical formulation and reproducible training.

[Production application](https://urbanflow-ai-rose.vercel.app) · [Model Intelligence](https://urbanflow-ai-rose.vercel.app/#/model) · [Release verification](docs/LIFECYCLE_RELEASE.md) · [Architecture](docs/ARCHITECTURE.md) · [Local replay runbook](docs/LOCAL_LIFECYCLE.md)

## UrbanFlow 2.0 review

Version 2.0 brings two model families into Forecast Studio and Model Intelligence. Historical v4 uses the frozen 2016 recursive model and its existing replay and registry. The clearly marked modern TLC experiment projects point forecasts for starts from today through six calendar months. It uses a separate frozen seasonal registry and official taxi-zone geography. The production link above serves the approved historical release.

[2.0 review and screenshots](docs/URBANFLOW_2_REVIEW.md) · [Modern API and setup](docs/MODERN_EXPERIMENT.md) · [Monthly ingestion and monitoring](docs/URBANFLOW_2_REVIEW.md#monthly-ingestion-and-prospective-monitoring)

## System architecture

The offline scaler and MiniBatch K-means centers fix the geography. The packaged panel supplies historical inference. The local ledger adds source availability times, immutable forecast issuance, delayed scoring and checksummed release decisions.

![Historical trips pass through a fixed cluster map. Packaged counts feed FastAPI, while the local ledger and registry serve Model Operations.](docs/diagrams/system-overview.svg)

[Editable system diagram](docs/diagrams/system-overview.mmd) · [Spatial data preparation and serving modes](docs/ARCHITECTURE.md#trip-preparation)

The target counts completed pickups that pass both pickup and drop-off coordinate, fare and trip-distance filters. January–June 2016 contributes **66,874,467 retained trips** and **524,040 region/quarter-hour rows**. The coordinate-derived map labels identify fitted point centroids. Availability of a completed trip depends on drop-off and source delivery. Source seals are needed for operational as-of replay. [Observation provenance](docs/observation-source-provenance.json) · [Region geography and names](docs/weather-and-region-names.md)

## Forecasting

A request supplies a New York historical origin, region and horizon of 1–48 steps. Frozen v4 uses 1,536 preceding bins, 46 ordered features and a global XGBoost estimator with 599 boosted trees. At each lead it blends the joint prediction with training-only calendar and seasonal information, then appends all 30 blended counts to the lag state before computing the next input. Historical requests share a bounded 32-origin cache of full joint trajectories.

![Ordered causal features feed the blend, predicted counts update the lag state, and the loop advances by 15 minutes until the joint forecast is complete.](docs/diagrams/recursive-inference.svg)

[Editable recursion diagram](docs/diagrams/recursive-inference.mmd) · [Frozen feature schema](backend/bundle/feature_schema.json) · [Forecast equations](https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/blob/main/README.md#mathematical-formulation)

The backend verifies model artifacts and ordered feature metadata before inference. The separately trained weather variant accepts six lagged ERA5 fields and is selected explicitly. Weather fields remain fixed through a trajectory and precede the origin by at least three hours. [Weather methods and evidence](docs/weather-and-region-names.md)

## Verified results

The sealed June 2016 test covers **79,200 predictions** from **55 non-overlapping origins**, **30 regions** and **48 leads**. Cumulative WAPE pools the requested leads. Individual WAPE scores only the named lead.

| Frozen v4 measure | Value |
|---|---:|
| 15-minute WAPE | 9.7507% |
| 12-hour cumulative WAPE | 11.6086% |
| Individual lead-48 WAPE | 13.5862% |
| 12-hour MAE | 14.5595 |
| 12-hour RMSE | 23.9458 |
| 12-hour R² | 0.960489 |
| 12-hour bias | +2.5667% |

The moving-block 95% interval for 12-hour WAPE is **10.7556–12.5330%**. Forecasts are point estimates. The weather variant scored **11.4395%** on the reused June diagnostic window. The direct residual head improved April–May development WAPE by **0.0019 percentage points**, with a paired 95% interval of **−0.0447 to +0.0503** points. The separate replay-trained candidate reports fit-only error. Frozen v4 remains champion while a compatible independent later holdout is unavailable. The synthetic release fixtures validate registry behavior. [Frozen benchmark ledger](backend/bundle/final_test_results.json) · [Research evaluation](https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/blob/main/docs/LOCAL_LIFECYCLE_RESULTS.md)

## Model Operations

Model Intelligence contains the animated forecasting pipeline, weather input visualization, recursive loop and benchmark cards. Its nine-stage workflow exposes data availability, the latest issued forecast, delayed outcomes, monitoring, candidate provenance, paired evaluation and release history. The replay timeline, cumulative and individual-step WAPE, regional drill-down and version checksums are available in the views below the workflow.

![Model Intelligence showing the forecast pipeline and frozen v4 benchmark](docs/screenshots/model-operations-desktop.png)

[Mobile](docs/screenshots/model-operations-mobile.png) · [Lifecycle workflow](docs/screenshots/model-lifecycle-workflow.png) · [Recursive forecasting](docs/screenshots/model-operations-pipeline.png)

### Historical replay and monitoring

Each forecast ID binds its origin, horizon, input fingerprint, artifact checksum and predicted path. Local replay validates the preceding bins at issuance and refuses a request when a required bin is unavailable. Labels can arrive later. Once all target bins are sealed, the ledger scores the forecast and updates freshness, missingness, coverage and lag-one shift diagnostics.

![Sealed historical inputs determine whether issuance succeeds. Issued forecasts wait for complete outcome bins before scoring and monitoring.](docs/diagrams/historical-replay.svg)

[Editable replay diagram](docs/diagrams/historical-replay.mmd) · [Replay runbook](docs/LOCAL_LIFECYCLE.md#ui-and-api) · [HTTP and restart evidence](docs/lifecycle-http-verification.json)

### Registration and release decisions

Offline training exports a candidate package and manifest. Registration verifies the artifact and feature contract. Historical qualification compares matching held-out origins with complete labels. The gate checks cumulative WAPE gain, paired uncertainty, first-step and regional error, and inference latency. Promotion changes the registry pointer for new IDs. Rollback restores the prior artifact. A rejected release leaves the active pointer in place.

![A registered candidate is scored on paired held-out origins. The gate records rejection or promotion, and rollback restores the prior artifact.](docs/diagrams/release-gate.svg)

[Editable release diagram](docs/diagrams/release-gate.mmd) · [Versioned release policy](backend/operations/policy.json) · [Recorded release verification](docs/LIFECYCLE_RELEASE.md#prediction-endpoint-evidence)

## API

Local FastAPI routes are at the root. The mounted deployment serves them under `/api`.

| Route | Purpose |
|---|---|
| `GET /health`, `GET /coverage` | Runtime status and supported historical range |
| `GET /regions`, `GET /weather` | Model centroids and lagged weather context |
| `POST /predict`, `POST /predict/batch` | Single-region or joint forecasts, weather optional in historical mode |
| `GET /historical`, `GET /activity`, `GET /insights` | Pre-origin counts, observed or forecast activity, and demand summaries |
| `GET /model/info`, `GET /model/metrics` | Model contract, provenance and frozen evidence |
| `GET /operations` | Local ledger status or the hosted read-only recording |
| `GET /operations/forecasts/{id}`, `POST /operations/forecasts` | Local result lookup and explicit replay issuance |

Send a historical forecast request from a terminal.

```sh
curl -fsS http://127.0.0.1:8000/predict \
  -H 'Content-Type: application/json' \
  -d '{"region":3,"datetime":"2016-06-15T12:00:00-04:00","horizon":48}'
```

For registry-backed requests use `mode: "historical_replay"` and a `forecast_id` on either prediction route. A new ID uses the current replay clock and active artifact. A matching retry returns the committed path. Full API descriptions are at [localhost:8000/docs](http://127.0.0.1:8000/docs). [Replay examples](docs/LOCAL_LIFECYCLE.md#ui-and-api)

## Run locally

Use Python 3.14 and Node.js 22.12+ or 24. Create the environment and start FastAPI from the repository root.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
.venv/bin/python -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

In a second terminal, install the frontend dependencies and start Vite.

```sh
npm --prefix frontend ci
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```

[Vite](http://127.0.0.1:5173) proxies `/api` to FastAPI. Windows users can use `py -3.14` and `.venv\Scripts\python.exe`. Set `URBANFLOW_REPLAY_DB` to a local ledger to enable replay. [Seed and verify the replay](docs/LOCAL_LIFECYCLE.md#four-cases-in-one-demo) · [Frontend setup](frontend/README.md)

## Deployment and validation

[The Vercel entry point](app.py) mounts FastAPI under `/api` and serves the React build at `/`. The hosted app exposes the checked-in replay recording and returns HTTP 405 for replay issuance. The Docker Compose setup serves the same packaged predictor. For mutable replay use a local SQLite ledger.

```sh
.venv/bin/python -m pytest -q backend/tests
npm --prefix frontend run typecheck
npm --prefix frontend run build
cd frontend
npx playwright install chromium
npm run test:e2e
```

Keep FastAPI running for the browser tests. The backend suite verifies artifact integrity, frozen prediction parity, input availability, candidate decisions, persistence and rollback. Browser tests cover all pages and replay interaction at desktop and mobile widths. [Release verification](docs/LIFECYCLE_RELEASE.md) · [License](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
