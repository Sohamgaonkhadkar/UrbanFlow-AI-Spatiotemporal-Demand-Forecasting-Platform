# UrbanFlow AI — frontend

UrbanFlow is a cinematic React application with five connected pages for NYC Yellow Taxi pickup forecasts. FastAPI serves the frozen historical XGBoost model, observations and provenance.

## Model Operations

Model Intelligence presents the animated forecast pipeline and June 2016 v4 benchmark from `GET /api/model/metrics`. Its nine-stage lifecycle workflow links recorded evidence to the timeline, paired evaluation, region views and version history. The historical chart remains available without a replay ledger. Replay, regional comparisons and version provenance use `GET /api/operations`. The production application reads a checked-in recording and labels simulated release decisions. The forecast pipeline shows frozen regional assignment, ordered causal features, recursive inference and local registry-backed issuance. [Desktop](../docs/screenshots/model-operations-desktop.png) · [Mobile](../docs/screenshots/model-operations-mobile.png) · [Forecast pipeline](../docs/screenshots/model-operations-pipeline.png) · [Lifecycle workflow](../docs/screenshots/model-lifecycle-workflow.png) · [Serving runbook](../docs/LOCAL_LIFECYCLE.md)

## Run locally

Start FastAPI on port 8000 using the [serving instructions](../README.md#run-locally), then run from the `frontend` directory:

```sh
npm ci
npm run dev
npm run typecheck
npm run build
```

The dev server proxies `/api` to the local backend. Set `URBANFLOW_DEV_API_TARGET` to change the proxy target, or `VITE_API_URL` to build against a separate API origin. The Vercel build uses same-origin `/api`. The UI reports an unavailable request without substituting generated demand values.

## Tests

```sh
npx playwright install chromium
npm run test:e2e
```

The tests cover real forecasts, error paths, navigation, responsive layouts, photographs, the cinematic scroll sequence and Esri tiles. The Model Operations tests check that the historical benchmark opens first, a synthetic release comparison is opt-in, and the mobile pipeline remains readable without a ledger. The replay checks cover delayed labels, the rejection reason, the active checksum and selection synced into City Explorer. Set `URBANFLOW_TEST_REPLAY_LIVE=1` with the local demo ledger to exercise the live Operations API. The default reads the checked-in hosted API response.

## City Explorer basemap
Esri **World Dark Gray Canvas** raster tiles (no API key needed to view), with
"Powered by Esri" attribution. If tiles can't load, the map falls back to a labelled
schematic coastline so markers and selection keep working.

Region markers sit at neighbourhood centroids. The inference service does not publish
K-Means cluster polygons, so no boundaries are drawn.

## Photography
All homepage imagery is real photography, not generated:

| Scene | Photograph | Photographer |
| --- | --- | --- |
| 01 — Arrival | Aerial Manhattan skyline, night | Olivia Chen |
| 02 — The city becomes data | Drone view, city at night | Charles Parker |
| 03 — Hidden patterns | Rainy Manhattan street | Jane Mir |
| 04 — See the future | Times Square at night | Mateusz Walendzik |
| 05 — Control room | NYC traffic beneath a bridge | Matthis Volquardsen |

Sourced via [Pexels](https://www.pexels.com) (free to use, no attribution required —
credited anyway). To swap any of them, replace the matching file in `public/images/`
and rebuild. Type contrast over each photograph was measured in-browser and clears
WCAG AAA for the display sizes used.

[Application screenshots](../docs/screenshots/)
