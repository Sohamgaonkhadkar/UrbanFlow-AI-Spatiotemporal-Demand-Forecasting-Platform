# UrbanFlow lifecycle release

Frozen v4 remains the historical champion. The `urbanflow-lifecycle` branches connect local replay to the ordinary prediction endpoints and add Model Operations to the existing Model Intelligence page. The release covers historical NYC Yellow Taxi pickup counts across 30 regions at 15-minute resolution.

## Model evidence

| Evidence | Result |
| --- | --- |
| Frozen June 2016 benchmark | 9.7507% first-step WAPE and 11.6086% cumulative 12-hour WAPE across 79,200 points. |
| April–May chronological development | 161,280 paired points. The direct residual head reached 11.3705% versus v4 at 11.3724% cumulative WAPE. Its paired 95% interval spanned zero and first-step error rose. |
| Replay-trained calibration | Three completed historical origins and 4,320 points. Fit-only cumulative WAPE moved from 11.4629% to 10.6718%. |
| Release experiment | Synthetic labels across 30 disjoint origins exercised a rejected candidate, a passing fixture and rollback. |
| Later historical evaluation | A genuinely independent compatible holdout remains unavailable. The official July file has zone IDs and lacks the original pickup and dropoff coordinates. |

[Research evaluation and training commands](https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/blob/urbanflow-lifecycle/docs/LOCAL_LIFECYCLE_RESULTS.md) · [Training manifest](https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/blob/urbanflow-lifecycle/reports/local_lifecycle/replay_training_manifest.json)

## Model Operations

Model Intelligence pairs the numbered forecast pipeline with the frozen June metric rail. The recursive SVG shows how blended predictions feed the next quarter hour. The weather branch shows historical context for v4 and six ERA5 inputs for the experimental model.

Under **Model Operations**, select any of the nine workflow stages to inspect actual ledger or recording evidence, then open the corresponding replay timeline, paired evaluation or model versions. The evaluation views distinguish the frozen benchmark, individual-step WAPE and the explicitly selected synthetic release comparison. Regions link to City Explorer, and Versions shows artifact and prediction checksums.

![Current Model Intelligence with the animated pipeline and benchmark cards](screenshots/model-operations-desktop.png)

[Before, from the original main-branch frontend](release-evidence/model-intelligence-before.png) · [Current mobile view](screenshots/model-operations-mobile.png) · [Desktop workflow](screenshots/model-lifecycle-workflow.png) · [Mobile workflow](screenshots/model-lifecycle-workflow-mobile.png) · [Recursive forecast loop](screenshots/model-operations-pipeline.png) · [Weather input](screenshots/model-operations-weather.png) · [Synthetic paired evaluation](screenshots/model-operations-evaluation.png)

## Prediction endpoint evidence

The replay begins with 120 historical outcome points at 7.2134% WAPE. A simulated late seal caused an HTTP 422 with 1,535 of 1,536 required context bins. In the synthetic comparison, the negative control scored 11.4988% cumulative WAPE versus 5.9035% for v4, and the passing calibration scored 0.2206% on the same fixture. The sealed trip fixture includes one trip picked up before a subsequent issue time and completed after it. The label counts it only once. Retrying the trip batch under either ID leaves evaluation and issued predictions unchanged.

The following rounded values are for region 7 at the same issue origin on both `/predict` and `/predict/batch`.

| Stage | Resolved artifact | Four predictions |
| --- | --- | --- |
| After rejection | `v4_calendar_feedback`, SHA-256 `7b96eaf0…` | 205.03, 231.03, 252.88, 273.87 |
| After promotion | `fixture_calibrated`, SHA-256 `4b3f9b02…` | 212.87, 238.78, 260.60, 281.85 |
| After rollback | `v4_calendar_feedback`, SHA-256 `7b96eaf0…` | 205.03, 231.03, 252.88, 273.87 |
| Retried promoted ID after rollback | Original `fixture_calibrated`, SHA-256 `4b3f9b02…` | 212.87, 238.78, 260.60, 281.85 |

The demo restarts the application lifespan at each boundary. A second check stops and starts two separate Uvicorn processes on the same ledger, confirms both routes still return the same paths and verifies that a new ID resolves to v4. [Full HTTP, SHA-256 and process restart evidence](lifecycle-http-verification.json) · [Reproduction runbook](LOCAL_LIFECYCLE.md)

## Verification and deployment

Run the backend and browser suites with the ordinary prediction API and the local demo ledger. The serving backend passed 32 tests, the React app passed type checking and its production build, and Chromium passed 42 browser tests, including lifecycle evidence, mobile layout and reduced-motion checks. The desktop and mobile screenshots were captured in Chromium from the authenticated Vercel preview. [Verification commands](LOCAL_LIFECYCLE.md#verification-commands) · [Architecture](ARCHITECTURE.md)

Vercel Preview serves the checked-in replay recording via `GET /api/operations` and the packaged historical model through `/api/predict` and `/api/predict/batch`. Replay writes require the local ledger. The production alias is reserved for the existing release. [Vercel preview configuration](../README.md#deployment-and-validation)

The preview was built from serving app revision `0ca93cfb97830011606df67ef792776c4f66b774`. Authenticated checks confirmed the sealed June benchmark, that the hosted operations record exactly matches the checked-in recording, the ordinary routes return the same v4 artifact and region predictions, and all three hosted replay issuance routes return HTTP 405. The production alias still resolves to its original deployment. [Open Model Operations](https://urbanflow-bxioiutut-gaonkhadkarsoham2006-5043.vercel.app/#/model) · [Vercel deployment](https://vercel.com/gaonkhadkarsoham2006-5043/urbanflow-ai/dpl_2A1Km71QZj8nGBq59kfhhoDkrPYi) · [Verification record](lifecycle-preview-verification.json)

## Architecture diagram verification

The audit covered all 33 Markdown files across the two repositories. Chromium checked 16 diagram placements directly on GitHub at 1,440 px and 360 px in both light and dark mode. The READMEs embed vector diagrams with linked Mermaid sources. The architecture guides also use native Mermaid where GitHub's mobile controls leave the labels visible. [Serving README captures](screenshots/diagrams/readme.png) · [Serving architecture captures](screenshots/diagrams/architecture.png) · [Research README captures](https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/blob/urbanflow-lifecycle/docs/screenshots/diagrams/readme.png) · [Research architecture captures](https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/blob/urbanflow-lifecycle/docs/screenshots/diagrams/architecture.png)

Each embedded diagram links to its editable Mermaid source. To update the vector, render the matching `.mmd` file with Mermaid 11.12 and keep the transparent background, native SVG text, and viewport dimensions. [Serving sources](diagrams/) · [Research sources](https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/tree/urbanflow-lifecycle/docs/diagrams)
