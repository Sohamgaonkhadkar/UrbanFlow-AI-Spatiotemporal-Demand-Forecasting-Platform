# UrbanFlow 2.0 approval preview

This review branch combines frozen historical v4 and an opt-in modern TLC experiment. The releases are independent. Historical v4 retains the 30 fitted 2016 regions, recursive inference, June benchmark, historical ERA5 experiment and registry-backed replay. Modern forecasting uses official TLC zones and a frozen distance/borough policy. Its experimental point forecasts support starts from today through six New York calendar months, in 15-minute steps with up to 12 hours per request.

## Preview and screenshots

Use Forecast Studio to switch modes. Model Intelligence shows the original v4 benchmark and replay controls alongside the modern architecture, development evidence, source freshness and prospective monitoring status.

| Actual preview | Desktop | Mobile |
| --- | --- | --- |
| Model Intelligence | [Desktop capture](screenshots/urbanflow-2/model-intelligence-desktop.png) | [Mobile capture](screenshots/urbanflow-2/model-intelligence-mobile.png) |
| Modern Forecast Studio | [Desktop capture](screenshots/urbanflow-2/forecast-desktop.png) | [Mobile capture](screenshots/urbanflow-2/forecast-mobile.png) |

[Historical v4 capture](screenshots/urbanflow-2/historical-v4-desktop.png) · [Mobile monitoring detail](screenshots/urbanflow-2/monitoring-mobile.png)

[Model families and API](MODERN_EXPERIMENT.md) · [Architecture](ARCHITECTURE.md) · [Existing historical replay runbook](LOCAL_LIFECYCLE.md)

## Monthly ingestion and prospective monitoring

![Scheduled forecasts are archived before eligible outcomes arrive. Checksummed outcome revisions produce one current score per issued forecast.](diagrams/prospective-monitoring.svg)

[Editable Graphviz diagram](diagrams/prospective-monitoring.dot) · [Workflow source](../.github/workflows/modern-tlc-monitor.yml)

- A monthly GitHub Actions job reads the official TLC catalog. It downloads newly eligible Yellow Taxi Parquet files and uses source ETags to detect updates to archived months. Each new source checksum produces an immutable version directory with zone counts, weekly profiles, and first-availability metadata. The workflow publishes aggregate data and manifests to the append-only `urbanflow-modern-archive` branch. Raw trips stay in a temporary directory.
- A daily job archives a next-day noon-to-midnight NYC forecast before outcomes arrive, including its issue time, model checksum, exact input versions and expected counts. Scoring checks availability and forecast integrity. Outcome revisions create separate records. Reporting uses the newest revision for each issuance, so reruns and revisions cannot multiply observations.
- November 2026–January 2027 are reserved for independent evaluation. The scheduled collector and serving archive reader exclude the three reserved months. Prospective scores remain experimental and separate from the independent release gate. DST transition dates whose original local timestamps are ambiguous are excluded from outcome scoring.
- An opted-in server reads the state directory through `URBANFLOW_MODERN_STATE_DIR`. A long-lived preview host can mount a read-only checkout of the archive branch, with updates applied by fast-forward. A stateless instance without this directory serves the bundled experiment and reports its archive as unconfigured.
- The workflow targets the archive branch only. GitHub enables scheduled runs after the workflow is approved onto the default branch. The review environment exercises the same ingestion and monitoring commands with a separate local archive.

The modern model artifact stays frozen when data updates. Every forecast identifies its eligible input snapshot separately. TLC's monthly release lag limits freshness, and this program forecasts recorded Yellow Taxi pickups rather than latent mobility demand. No prediction intervals have been independently validated. [NYC TLC trip records](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page)

## Reproduce the preview

From the serving repository, with the pinned Python and frontend dependencies installed and the research repository checked out beside it:

```bash
state=/tmp/urbanflow-2-preview-state
python ../UBER-DEMAND-PREDICTION/experiments/modern_forecasting/operations/monthly.py --state "$state" --bootstrap
PYTHONPATH=backend python -m modern.monitor --state "$state" issue
PYTHONPATH=backend python -m modern.monitor --state "$state" score
URBANFLOW_MODERN_EXPERIMENT=1 npm run build --prefix frontend
URBANFLOW_MODERN_EXPERIMENT=1 URBANFLOW_MODERN_STATE_DIR="$state" uvicorn app:app --host 0.0.0.0 --port 3000
```

The optional bootstrap archives the already examined October 2026 data for the preview. Normal scheduled runs begin with newly published unreserved months after October. Keep the archive on a durable volume for meaningful prospective monitoring.

## Release checklist

- [x] Keep the frozen v4 model, observation panel, weather bundle and historical MLOps artifacts.
- [x] Isolate the frozen modern artifact, publication-aware inputs and independent review gate.
- [x] Verify current-day and six-month starts plus coherent zone, region, borough and city aggregation.
- [x] Exercise monthly ingestion, immutable versioning, forecast issuance and delayed scoring.
- [x] Pass backend, research and browser regressions and inspect the preview on desktop and mobile.
- [x] Capture current application screenshots and update both repositories' architecture guides.
- [ ] Approve the 2.0 preview before any production cutover or default-branch merge.
- [ ] Run the independent modern evaluation when the reserved official releases are available. Record gate and review decisions before any promotion.

[Verification evidence](release-evidence/urbanflow-2-verification.json)
