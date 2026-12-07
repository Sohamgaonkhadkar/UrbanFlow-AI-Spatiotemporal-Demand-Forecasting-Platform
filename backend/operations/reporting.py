"""Present auditable replay events and forecast metrics to the operations view."""
import json

from operations.replay import instant, monitoring_state, scored, utc
from operations.storage import connection
from service import STEP


def benchmark(store):
    metrics = store.metrics()
    selected = metrics["selected"]
    steps = sorted(set(selected["cumulative"]) | set(selected["at_lead"]), key=int)
    return dict(
        period=metrics["period"], origins=metrics["origins"], points=metrics["points"],
        model_id=store.bundle["candidate_id"], wape_95ci=selected["WAPE_95CI"],
        provenance=store.provenance("baseline"),
        horizons=[dict(steps=int(k), cumulative=selected["cumulative"].get(k, {}).get("WAPE"),
                       individual=selected["at_lead"].get(k, {}).get("WAPE")) for k in steps],
    )


def replay_events(db, clock, decisions):
    events = []
    for row in db.execute("SELECT * FROM forecasts ORDER BY issued_at DESC,rowid DESC LIMIT 8"):
        forecast = json.loads(row["body"])
        evaluation = scored(db, row, clock)
        events.append(dict(id=row["forecast_id"], kind="issued", at=row["issued_at"],
                           title="Forecast issued", model_id=forecast["provenance"]["model_id"],
                           forecast_id=row["forecast_id"], steps=row["horizon"],
                           audit_order=forecast.get("audit_order", 0)))
        if evaluation["scored_at"] is not None:
            events.append(dict(id=row["forecast_id"]+"-score", kind="scored", at=evaluation["scored_at"],
                               title="Forecast scored", forecast_id=row["forecast_id"],
                               metrics=evaluation["metrics"]))
    delayed = db.execute(
        "SELECT event_time,available_at FROM bins WHERE julianday(event_time)+15.0/1440 < julianday(?) "
        "AND (julianday(available_at)-julianday(event_time))*1440 > 15.001 "
        "ORDER BY event_time DESC LIMIT 4", (utc(clock),),
    )
    for row in delayed:
        due = instant(row["event_time"])+STEP
        available = instant(row["available_at"])
        is_available = available <= clock
        events.append(dict(id="delayed-"+row["event_time"], kind="delayed", at=utc(due),
                           title="Label delayed", event_time=row["event_time"],
                           available_at=row["available_at"] if is_available else None))
    labels = {"rejected": "Challenger rejected", "promoted": "Challenger promoted", "rollback": "Champion restored"}
    for item in reversed(decisions):
        details = item["details"]
        replay_as_of = details.get("replay_as_of")
        events.append(dict(id=f"decision-{item['id']}", kind=item["action"], at=replay_as_of,
                           recorded_at=item["recorded_at"], title=labels[item["action"]],
                           model_id=item["model_id"], decision_id=item["id"], audit_order=details.get("audit_order", 0)))
    return sorted(events, key=lambda e: (e["at"] or "", e.get("audit_order", 0)))


def operations_report(path, store):
    with connection(path) as db:
        report = monitoring_state(db, store.release_contract)
        report["timeline"] = replay_events(db, instant(report["as_of"]), report["registry"]["history"]) if report["as_of"] else []
    report["benchmark"] = benchmark(store)
    return report
