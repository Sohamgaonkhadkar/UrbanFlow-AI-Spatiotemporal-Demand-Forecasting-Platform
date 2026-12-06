# UrbanFlow serving and release architecture

UrbanFlow forecasts retained completed NYC Yellow Taxi pickups across 30 fitted regions in 15-minute bins, up to 48 steps ahead. The research repository owns offline fitting and evaluation. The serving application owns the model contract, inference, replay state and the React interface. [Research architecture](https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/blob/urbanflow-lifecycle/docs/ARCHITECTURE.md)

```mermaid
flowchart TB
    Trips["Coordinate-bearing completed trip records"] --> Filter["Bounds, fare and distance filters, stable trip IDs"]
    Filter --> Group["Frozen scaler and K-means, 30 pickup regions"]
    Seals["Source arrival times and finalized quarter-hour seals"] --> Bins
    Group --> Bins["Dense regional counts with event and availability times"]
    Bins --> Ledger["Local SQLite event ledger"]
    Archive["Frozen v4 and historical count panel"] --> Historical["Default historical prediction"]
    Ledger --> AsOf["Sealed bins before origin, visible at issue time"]
    AsOf --> Recursive["Ordered features, joint v4 prediction, calendar blend"]
    Historical --> Recursive
    Recursive --> Feedback["Append 30 blended counts and advance one step"]
    Feedback -->|"Up to 48 steps"| Recursive
    Registry["Active and previous checksummed model pointers"] --> Replay["Local historical_replay prediction"]
    Replay --> AsOf
    Feedback --> Issued["Immutable replay forecasts and model / input hashes"]
    Bins --> Outcome["Labels only as available, score each complete forecast"]
    Issued --> Outcome
    Outcome --> Monitor["Freshness, missingness, lag-1 shift, coverage and error"]
    Outcome --> Export["Complete nonoverlapping forecast paths"]
    Export --> Research["Research fit, chronological comparison, JSON package and manifest"]
    Research --> Gate["Paired gate on independent compatible later observations"]
    Ledger --> Gate
    Gate --> Registry
    Registry --> Decision["Rejections, promotions and rollback history"]
```

Each recursive step predicts all 30 regions from the same historical context and appends the final calendar-blended vector before generating the next feature row. Replay corrections apply to the frozen path under their declared contract. A ledger forecast request binds its ID to the origin, horizon, exact input fingerprint, selected model and stored trajectory. Retrying a forecast ID with matching parameters retrieves the committed path. A new ID takes the current active pointer.

```mermaid
flowchart LR
    subgraph Research["Research GitHub repository"]
        Fit["Chronological training"] --> Manifest["Manifest and checksummed candidate"]
        Benchmark["Sealed June 2016 benchmark"]
    end
    subgraph Serving["Serving GitHub repository"]
        Manifest --> CLI["Local ingestion and release CLI"]
        CLI --> SQLite["Local SQLite registry and replay ledger"]
        SQLite --> Api["FastAPI /predict and /predict/batch"]
        SQLite --> Status["FastAPI /operations"]
        Benchmark --> Api
        Status --> Local["Local Model Operations in React"]
        SQLite --> Snapshot["Versioned replay recording"]
    end
    subgraph Preview["Vercel preview or production build"]
        Snapshot --> Hosted["Read-only GET /api/operations"]
        HostPredict["Packaged frozen /api/predict and /api/predict/batch"]
        Hosted --> Model["Model Intelligence / Model Operations"]
        HostPredict --> Studio["Historic forecasts, Forecast Studio and maps"]
    end
```

| Surface | Forecasts and state |
| --- | --- |
| Default historical routes and Forecast Studio | Packaged v4 or explicitly selected weather variant and the frozen 2016 panel. Forecasts include artifact provenance. |
| Local replay routes and Model Operations | With `URBANFLOW_REPLAY_DB`, the ordinary prediction routes accept `mode: historical_replay` and persist issuance. The CLI ingests data and manages the active pointer. |
| Hosted preview | Existing production-style historical inference plus recorded operations data. Replay issuance returns HTTP 405. |

The trip fixture exercises a pickup at 12:07, an issue at 12:15, a trip completion at 12:22, feed availability at 12:24 and seal at 12:30. The trip belongs to the 12:00 quarter. Forecasts before the seal cannot use that quarter's finalized count. A matching sealed-bin retry adds zero observations, while conflicting values fail. [Runbook and API examples](LOCAL_LIFECYCLE.md) · [HTTP release evidence](lifecycle-http-verification.json)

A historical promotion requires a compatible independent holdout with complete labels and a passing paired WAPE, regional and latency gate. The isolated synthetic run verifies mechanics. Frozen v4 remains the champion for historical forecasts. [Current release and evidence](LIFECYCLE_RELEASE.md)
