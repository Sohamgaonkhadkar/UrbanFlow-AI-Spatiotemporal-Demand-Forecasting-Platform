# Modern Forecast Studio experiment

The preview offers two modes in Forecast Studio. **Historical v4** uses the existing 2016 inference bundle, model selection, and replay workflow. **Modern experiment** uses a separate immutable Yellow Taxi registry and the latest eligible TLC archive in that registry. The modern mode accepts starts from now through six New York calendar months ahead and 1–48 quarter-hour steps. It serves experimental point forecasts with the independent release gate marked pending.

The modern model uses dated weekly aggregate counts and frozen distance/borough routing. Each response reports issue time, start cohort, elapsed seconds, latest eligible TLC month and availability, version, registry digest and interval status. Current trip observations and weather are not used. The same rounded zone forecast is the source for all resolutions. The 30-region forecast sums official TLC zones using the research crosswalk. [Research study](https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/tree/urbanflow-2-research-review/experiments/modern_forecasting/distance) · [Experimental registry](../backend/modern/bundle/registry.json)

## API

| Route | Method | Purpose |
| --- | --- | --- |
| `/api/modern/catalog` | GET | Date bounds and IDs for 262 zones, 30 regions and five boroughs |
| `/api/modern/monitoring` | GET | Eligible input snapshot and prospective outcome coverage |
| `/api/modern/predict` | POST | One zone, region, borough or city path |
| `/api/modern/predict/batch` | POST | All resolutions for each requested step |

Use the returned next quarter hour for a same-day request. The city uses `location_id: null`; borough IDs are names; taxi-zone and region IDs are integers. ISO times can include an offset; offset-free times are read as New York wall time. Local DST ambiguity requires an explicit offset.

```bash
urbanflow_origin=http://localhost:3000
start=$(curl -fsS "$urbanflow_origin/api/modern/catalog" | jq -r .earliest_start)
jq -n --arg start "$start" '{datetime:$start,horizon:1,level:"zone",location_id:132}' |
  curl -fsS "$urbanflow_origin/api/modern/predict" -H 'Content-Type: application/json' -d @-
furthest=$(curl -fsS "$urbanflow_origin/api/modern/catalog" | jq -r .latest_start_date)
jq -n --arg start "${furthest}T12:00" '{datetime:$start,horizon:48}' |
  curl -fsS "$urbanflow_origin/api/modern/predict/batch" -H 'Content-Type: application/json' -d @-
```

## Run locally

With the existing serving and frontend dependencies installed, start the combined app from the repository root.

```bash
URBANFLOW_MODERN_EXPERIMENT=1 npm run build --prefix frontend
URBANFLOW_MODERN_EXPERIMENT=1 uvicorn app:app --host 0.0.0.0 --port 3000
python -m pytest -q backend/tests
```

Vercel preview builds enable the mode. The experimental module rejects requests in Vercel production, including when the local opt-in variable is present.

[Monthly ingestion and prospective monitoring](URBANFLOW_2_REVIEW.md#monthly-ingestion-and-prospective-monitoring) define the archive and its approval boundary.
