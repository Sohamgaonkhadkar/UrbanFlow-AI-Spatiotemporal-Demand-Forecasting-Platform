# UrbanFlow serving and release architecture

UrbanFlow forecasts retained completed NYC Yellow Taxi pickups across 30 fitted regions in 15-minute bins, up to 48 steps ahead. The research repository owns offline fitting, data preparation and evaluation. The serving application owns the model contract, inference, replay state and React interface. [Research architecture](https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/blob/urbanflow-lifecycle/docs/ARCHITECTURE.md)

## Trip preparation

The offline scaler and 30 MiniBatch K-means centers fix the geography. The input filter checks coordinates, fare, and distance on completed trips. For replay, source logs record arrivals and seals, which determine when each pickup quarter is available.

```mermaid
---
config:
  htmlLabels: false
  flowchart:
    htmlLabels: false
    nodeSpacing: 24
    rankSpacing: 32
    curve: linear
---
flowchart TD
  Trips["Filtered trips"] --> Assign["Assign pickup to<br/>nearest center"]
  Geography["Frozen scaler<br/>and K-means"] --> Assign
  Assign --> Count["Count pickups by<br/>region and quarter"]
  Count --> Panel["Packaged 2016<br/>observation panel"]
  Count --> Ledger["Source-sealed bins"]
  Logs["Arrival and<br/>seal logs"] --> Ledger
```

## Forecast inference

Historical requests use the packaged observation panel. Local replay uses preceding bins that were already sealed at issuance. The opt-in historical weather variant adds six lagged ERA5 inputs. The shared recursive path builds ordered lag, rolling, time, and calendar features, then blends the joint XGBoost output with the training-only calendar profile.

```mermaid
---
config:
  htmlLabels: false
  flowchart:
    htmlLabels: false
    nodeSpacing: 24
    rankSpacing: 32
    curve: linear
---
flowchart TD
  History["Preceding counts"] --> Features["Ordered features"]
  Weather["Optional ERA5<br/>historical inputs"] --> Features
  Features --> Model["XGBoost and<br/>calendar blend"]
  Model --> Append["Append all 30<br/>regional predictions"]
  Append -->|Next quarter| Features
  Append -->|Horizon reached| Forecast["Joint forecast<br/>up to 48 steps"]
```

## Local replay issuance

Both modes share `/predict` and `/predict/batch`. In `historical_replay` mode, the service resolves the checksummed active artifact at issue time and applies its declared correction after recursion. SQLite binds each forecast ID to its origin, horizon, input fingerprint, artifact, and trajectory. Matching retries retrieve that commitment. New IDs use the current active pointer. [Runbook and API examples](LOCAL_LIFECYCLE.md)

```mermaid
---
config:
  htmlLabels: false
  flowchart:
    htmlLabels: false
    nodeSpacing: 24
    rankSpacing: 32
    curve: linear
---
flowchart TD
  Path["Frozen joint path"] --> Correction["Apply any active<br/>candidate correction"]
  Active["Active artifact<br/>from registry"] --> Correction
  Correction --> Save["Store forecast and<br/>provenance in SQLite"]
  Save --> Score["Score once all<br/>target bins arrive"]
  Score --> Monitor["Replay monitoring"]
```

## Candidate release

Complete, nonoverlapping replay windows can feed offline training. A candidate package includes its JSON artifact, checksum, and manifest. Historical release requires compatible later labels, with a paired gate for WAPE, regional error, and latency.

```mermaid
---
config:
  htmlLabels: false
  flowchart:
    htmlLabels: false
    nodeSpacing: 24
    rankSpacing: 32
    curve: linear
---
flowchart TD
  Windows["Completed replay<br/>windows"] --> Fit["Fit candidate offline"]
  Fit --> Register["Register hashed<br/>candidate"]
  Register --> Gate{"Paired release gate"}
  Holdout["Independent<br/>later holdout"] --> Gate
  Gate -->|Pass| Promote["Promote candidate"]
  Gate -->|Fail| Reject["Record rejection"]
  Promote --> Rollback["Rollback restores<br/>prior artifact"]
```

## Model Operations in the preview

The held-out historical benchmark and the replay recording come from separate endpoints. Replay includes the timeline, a synthetic release comparison, regions, and versions. The hosted API returns the recording in read-only mode.

```mermaid
---
config:
  htmlLabels: false
  flowchart:
    htmlLabels: false
    nodeSpacing: 24
    rankSpacing: 32
    curve: linear
---
flowchart TD
  June["Sealed June 2016<br/>v4 benchmark"] --> Metrics["/api/model/metrics"]
  Demo["Versioned replay<br/>and synthetic demo"] --> Ops["/api/operations"]
  Metrics --> Page["Model Operations"]
  Ops --> Page
```

| Surface | Forecasts and state |
| --- | --- |
| Default historical routes and Forecast Studio | Packaged v4 or explicitly selected weather variant, frozen 2016 observations and artifact provenance. |
| Local Model Operations | The benchmark comes from `/model/metrics` independently of replay. With `URBANFLOW_REPLAY_DB`, the other views use `/operations` and the ordinary prediction routes can issue immutable replay trajectories. |
| Vercel preview | Same historical inference plus recorded operations data. Replay issuance returns HTTP 405. |

Outcome scoring waits until every target bin is available. The trip fixture covers a pickup at 12:07, attempted issue at 12:15, trip completion at 12:22, feed arrival at 12:24 and seal at 12:30. The trip contributes to the 12:00 quarter after its seal. A matching sealed-bin retry adds zero observations. Conflicting values fail. [HTTP release evidence](lifecycle-http-verification.json)

A historical promotion requires a compatible independent holdout with complete labels and a passing paired WAPE, regional and latency gate. The isolated synthetic run exercises release mechanics. Frozen v4 remains the historical champion. [Release and evidence](LIFECYCLE_RELEASE.md)
