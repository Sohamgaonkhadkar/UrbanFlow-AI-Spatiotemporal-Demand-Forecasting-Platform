import { useCallback, useEffect, useState } from "react";
import { api, nyShort, regionById } from "@/lib/data";

interface RegionalScore {
  region: number;
  active: { wape: number | null };
  candidate: { wape: number | null };
}

interface Operations {
  scope: "historical" | "fixture";
  source?: "recorded_demo";
  recorded_run?: {
    normal_wape: number | null;
    delayed: { missingness: { missing: number; expected: number }; forecast_blocked: string };
    decisions: Record<string, { action: string }>;
    restored_model: string;
  };
  as_of: string | null;
  freshness: { warning: boolean; minutes_after_latest_bin_close: number | null; recent_overdue_bins: number } | null;
  missingness: { missing: number; expected: number } | null;
  feature_shift: { relative_l1: number | null; warning: boolean } | null;
  observed_error: { model_id: string; label_fraction: number; metrics: { wape: number | null } | null } | null;
  latest_completed_error: { model_id: string; metrics: { wape: number | null } } | null;
  registry: {
    active: string;
    previous: string | null;
    last_decision: { action: string; details: { reasons: string[] } } | null;
    latest_evaluation: {
      model_id: string;
      action: string;
      details: {
        compared_with: string;
        reasons: string[];
        evidence: { kind: string; start: string; end_exclusive: string };
        metrics: { regions: RegionalScore[]; origins: number };
      };
    } | null;
  };
}

function percent(value: number | null | undefined) {
  return value == null ? "—" : `${value.toFixed(2)}%`;
}

export default function HistoricalOperations() {
  const [report, setReport] = useState<Operations>();
  const [error, setError] = useState<string>();
  const [loading, setLoading] = useState(true);
  const refresh = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(undefined);
    try {
      setReport(await api<Operations>("/operations", { signal }));
    } catch (failure) {
      if (!signal?.aborted) {
        setReport(undefined);
        setError(failure instanceof Error ? failure.message : "Replay status is unavailable.");
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    return () => controller.abort();
  }, [refresh]);

  const decision = report?.registry.last_decision;
  const evaluation = report?.registry.latest_evaluation;
  const window = evaluation?.details.evidence;
  const recording = report?.source === "recorded_demo" ? report.recorded_run : undefined;
  return (
    <section className="rule-t mt-8 bg-obsidian px-5 py-8 sm:px-8" aria-labelledby="operations-title">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h2 id="operations-title" className="display text-3xl text-chalk">Historical replay operations</h2>
        {!recording && <button className="border border-white/20 px-3 py-2 text-sm text-chalk hover:border-signal"
          disabled={loading} onClick={() => void refresh()}>
          Refresh replay status
        </button>}
      </div>
      {loading && <p className="mt-4 text-sm text-steel" role="status">Loading replay status…</p>}
      {error && <p className="mt-4 text-sm text-steel" role="status">{error}</p>}
      {report && (
        <>
          {report.scope === "fixture" && (
            <p className="mt-4 text-sm text-volt">
              {recording ? "Read-only recording of a historical replay." : "Demo ledger."}{" "}
              Release evaluations use synthetic labels.
            </p>
          )}
          {recording && (
            <details className="mt-4">
              <summary className="cursor-pointer text-sm text-signal">What happened in the demo</summary>
              <ol className="my-3 list-decimal space-y-2 pl-5 text-sm text-chalk">
                <li>The first completed forecast scored {percent(recording.normal_wape)} WAPE on historical counts.</li>
                <li>A late batch left {recording.delayed.missingness.missing} of {recording.delayed.missingness.expected} required bins missing. The forecast was blocked.</li>
                <li>The gate {recording.decisions.fixture_bad.action} the intentionally bad candidate and {recording.decisions.fixture_calibrated.action} the calibrated demo candidate.</li>
                <li>Rollback restored <code>{recording.restored_model}</code>.</li>
              </ol>
            </details>
          )}
          {report.as_of && <p className="mt-3 text-sm text-steel">Replay clock {nyShort(new Date(report.as_of))} New York time</p>}
          <dl className="mt-5 grid gap-4 text-sm text-chalk md:grid-cols-2">
            <div><dt className="text-steel">Active replay model</dt><dd className="break-all">{report.registry.active}</dd></div>
            <div><dt className="text-steel">Previous known-good model</dt><dd>{report.registry.previous ?? "None"}</dd></div>
            <div><dt className="text-steel">Last release decision</dt><dd>{decision?.action ?? "No decisions"}</dd></div>
            <div><dt className="text-steel">Decision reason</dt><dd>{decision?.details.reasons.join(" ") ?? "—"}</dd></div>
            <div><dt className="text-steel">Freshness</dt><dd>{report.freshness
              ? `${report.freshness.warning ? "Warning" : "Current"} · ${report.freshness.recent_overdue_bins} recently overdue bins`
              : "Awaiting replay clock"}</dd></div>
            <div><dt className="text-steel">Missing context</dt><dd>{report.missingness
              ? `${report.missingness.missing} of ${report.missingness.expected} bins` : "—"}</dd></div>
            <div><dt className="text-steel">Lag-1 feature shift</dt><dd>{report.feature_shift?.relative_l1 != null
              ? `${percent(report.feature_shift.relative_l1 * 100)}${report.feature_shift.warning ? " · Warning" : ""}`
              : "Awaiting complete comparison windows"}</dd></div>
            <div><dt className="text-steel">Latest completed forecast WAPE</dt><dd>{report.latest_completed_error
              ? `${percent(report.latest_completed_error.metrics.wape)} · ${report.latest_completed_error.model_id}`
              : "Awaiting complete forecast outcomes"}</dd></div>
            {report.observed_error && report.observed_error.label_fraction < 1 && (
              <div><dt className="text-steel">Latest forecast outcome coverage</dt>
                <dd>{percent(100 * report.observed_error.label_fraction)}</dd></div>
            )}
          </dl>
          {evaluation && window && (
            <div className="mt-6">
              <h3 className="display text-xl text-chalk">Latest release evaluation</h3>
              <p className="my-2 text-sm text-steel">
                {nyShort(new Date(window.start))} to {nyShort(new Date(window.end_exclusive))} New York time
                {" · "}{evaluation.details.metrics.origins} origins
                {" · "}{window.kind === "synthetic_fixture" ? "Synthetic release fixture" : "Later holdout"}
              </p>
              <p className="my-2 break-all text-sm text-steel">
                {evaluation.model_id} compared with {evaluation.details.compared_with} · {evaluation.action}
              </p>
              <ul className="my-2 list-disc pl-5 text-sm text-steel">
                {evaluation.details.reasons.map((reason) => <li key={reason}>{reason}</li>)}
              </ul>
              <details className="mt-3">
                <summary className="cursor-pointer text-sm text-signal">Regional 12-hour WAPE</summary>
                <div className="overflow-auto">
                  <table className="mt-3 w-full text-left text-sm text-chalk">
                    <thead className="text-steel">
                      <tr><th scope="col">Region</th><th scope="col">Incumbent</th><th scope="col">Challenger</th></tr>
                    </thead>
                    <tbody>
                      {evaluation.details.metrics.regions.map((row) => (
                        <tr className="rule-t" key={row.region}>
                          <th scope="row" className="py-2 font-normal">{row.region} · {regionById(row.region)?.name}</th>
                          <td>{percent(row.active.wape)}</td><td>{percent(row.candidate.wape)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            </div>
          )}
        </>
      )}
    </section>
  );
}
