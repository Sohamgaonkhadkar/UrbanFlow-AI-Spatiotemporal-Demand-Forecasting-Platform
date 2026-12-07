# UrbanFlow serving and release architecture

UrbanFlow forecasts retained completed NYC Yellow Taxi pickups across 30 fitted regions in 15-minute bins, up to 48 steps ahead. The research repository owns offline fitting, data preparation and evaluation. The serving application owns the model contract, inference, replay state and React interface. [Research architecture](https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/blob/urbanflow-lifecycle/docs/ARCHITECTURE.md)

```mermaid
flowchart TB
    Trip["Completed trips"] --> Filter["Filter coordinates, fare and distance"]
    Geo["Scaler and 30 MiniBatch K-means centers fitted offline"] --> Assign
    Filter --> Assign["Scale pickup coordinates and assign to the nearest fixed center"]
    Assign --> Count["Count retained trips per pickup quarter and region"]
    Count --> Panel["Packaged 2016 observation panel"]
    Count --> Seal["Source-sealed counts with event and availability times"]
    Log["Independent arrival and seal records"] --> Seal
    Panel --> Hist["Default historical mode uses preceding panel observations"]
    Seal --> Replay["Local replay uses preceding bins visible by issuance"]
    Hist --> Feature["Build ordered lags, rolling statistics, time and calendar features"]
    Replay --> Feature
    Weather["Optional historical variant: 6 lagged ERA5 inputs"] --> Feature
    Feature --> Model["Joint v4 XGBoost prediction with training-only calendar blend"]
    Model --> Append["Append all 30 blended counts and advance one step"]
    Append -->|"Through 48 steps"| Feature
    Append --> Path["Complete frozen forecast path"]
    Path --> Public["Ordinary historical response"]
    Path --> Ledger["Persist local replay path and provenance in SQLite"]
    Registry["Checksummed active model resolved at issue time"] -->|"Apply declared correction after recursion"| Ledger
```

Replay issuance shares `/predict` and `/predict/batch` with historical serving. A caller selects `historical_replay` and supplies a forecast ID. Each committed ID binds the origin, horizon, exact input fingerprint, selected artifact and trajectory. A matching retry retrieves that commitment. A new ID uses the current active pointer. [Runbook and API examples](LOCAL_LIFECYCLE.md)

```mermaid
flowchart LR
    subgraph Research["Research repository"]
        June["Sealed June 2016 v4 benchmark"]
        Train["Offline candidate fit from complete nonoverlapping paths"]
        Train --> Package["Checksummed JSON candidate and manifest"]
    end
    subgraph Serving["Local serving repository workflow"]
        Paths["Issued replay forecasts and available labels"] --> Score["Complete-window scoring and monitoring"]
        Score --> Train
        Package --> Gate["Register and evaluate on independent compatible later labels"]
        Gate --> Registry["Record rejection or advance active registry pointer"]
        Registry --> Rollback["Rollback restores previous artifact for new IDs"]
        Fixture["Observed replay examples and isolated synthetic release fixture"] --> Recording["Versioned demo recording"]
    end
    subgraph Frontend["React page and hosted preview"]
        June --> Metrics["GET /api/model/metrics"]
        Metrics --> Benchmark["Opening Model Operations view: historical benchmark"]
        Recording --> Hosted["Preview GET /api/operations: read-only recording"]
        Hosted --> Detail["Replay timeline, labelled synthetic comparison, regions and versions"]
    end
```

| Surface | Forecasts and state |
| --- | --- |
| Default historical routes and Forecast Studio | Packaged v4 or explicitly selected weather variant, frozen 2016 observations and artifact provenance. |
| Local Model Operations | The benchmark comes from `/model/metrics` independently of replay. With `URBANFLOW_REPLAY_DB`, the other views use `/operations` and the ordinary prediction routes can issue immutable replay trajectories. |
| Vercel preview | Same historical inference plus recorded operations data. Replay issuance returns HTTP 405. |

Outcome scoring waits until every target bin is available. The trip fixture covers a pickup at 12:07, attempted issue at 12:15, trip completion at 12:22, feed arrival at 12:24 and seal at 12:30. The trip contributes to the 12:00 quarter after its seal. A matching sealed-bin retry adds zero observations. Conflicting values fail. [HTTP release evidence](lifecycle-http-verification.json)

A historical promotion requires a compatible independent holdout with complete labels and a passing paired WAPE, regional and latency gate. The isolated synthetic run exercises release mechanics. Frozen v4 remains the historical champion. [Release and evidence](LIFECYCLE_RELEASE.md)
