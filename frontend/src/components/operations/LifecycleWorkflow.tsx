import { useState } from "react";
import { Activity, ArrowRight, CheckCircle2, Clock3, Database, FlaskConical, GitBranch, ScanLine, ShieldCheck, Upload } from "lucide-react";

import { coverage, nyShort } from "@/lib/data";
import { control } from "./EvaluationPanel";
import { modelLabel, percent, type Operations } from "./types";

const stages = [
  { label: "Historical data", note: "Observed trip counts", icon: Database },
  { label: "Availability validation", note: "Check sealed input bins", icon: ScanLine },
  { label: "Forecast issuance", note: "Persist the issued path", icon: Upload },
  { label: "Delayed outcomes", note: "Score after bins seal", icon: Clock3 },
  { label: "Monitoring", note: "Read health and coverage", icon: Activity },
  { label: "Candidate training", note: "Fit offline and register", icon: FlaskConical },
  { label: "Paired evaluation", note: "Compare the same origins", icon: CheckCircle2 },
  { label: "Release gate", note: "Check qualification", icon: ShieldCheck },
  { label: "Model decisions", note: "Promote, reject or roll back", icon: GitBranch },
] as const;

type EvidenceLink = "evaluation" | "replay" | "versions";
type StageEvidence = { detail: string; rows: [string, string | number][]; link?: EvidenceLink };
const ny = (stamp: string | null | undefined) => stamp ? `${nyShort(new Date(stamp))} NY` : "Unavailable";
const quantity = (n: number | undefined) => n == null ? "Unavailable" : n.toLocaleString();

function stageEvidence(report: Operations): StageEvidence[] {
  const events = report.timeline ?? [];
  const issued = events.filter(event => event.kind === "issued").at(-1);
  const late = events.find(event => event.kind === "delayed");
  const scored = events.filter(event => event.kind === "scored").at(-1);
  const evaluation = report.registry.latest_evaluation;
  const assessed = evaluation?.details.metrics;
  const candidate = report.registry.candidates.find(item => item.model_id === evaluation?.model_id) ?? report.registry.candidates.at(-1);
  const decisions = report.registry.history ?? [];
  const fixture = report.scope === "fixture";
  const scope = fixture ? "Synthetic release demo" : "Historical replay ledger";
  const gateReason = evaluation?.details.reasons[0];
  const interval = assessed?.paired_gain_95ci;
  const blocked = report.recorded_run?.delayed?.forecast_blocked;

  return [
    {
      detail: "Observed completed Yellow Taxi pickups supply the historical panel. Spatial assignments and quarter-hour counts use the frozen model geography.",
      rows: [["Retained pickups", quantity(coverage.retained_trip_count)], ["Replay clock", ny(report.as_of)],
        ...(report.recorded_run?.staged_bins == null ? [] : [["Bins staged in the recording", quantity(report.recorded_run.staged_bins)] as [string, string]])],
    },
    {
      detail: blocked ?? "Issuance requires every preceding input bin to be sealed by the replay clock. Unknown bins stay unavailable.",
      rows: [["Missing at current clock", quantity(report.missingness?.missing)],
        ["Required history bins", quantity(report.missingness?.expected)],
        ["Late event", late ? ny(late.at) : "No delay in recent events"]],
      link: "replay",
    },
    {
      detail: "The ledger binds each forecast ID to its origin, artifact and predicted path. A matching retry returns that path.",
      rows: [["Latest issued ID", issued?.forecast_id ?? issued?.id ?? "Awaiting issuance"], ["Model", issued?.model_id ? modelLabel(issued.model_id) : "Unavailable"],
        ["Issued at", ny(issued?.at)], ["Horizon", issued?.steps ? `${issued.steps * 15} minutes` : "Unavailable"]],
      link: "replay",
    },
    {
      detail: fixture ? "The recording simulates a late seal over observed counts. Completed scores use the available outcome bins." : "The ledger scores a forecast once all target bins are sealed.",
      rows: [["Late bin available at", late?.available_at ? ny(late.available_at) : "Unavailable"], ["Latest completed WAPE", percent(report.latest_completed_error?.metrics.wape)],
        ["Scored forecast", scored?.forecast_id ?? "Awaiting score"], ["Latest label coverage", percent(report.observed_error ? report.observed_error.label_fraction * 100 : null)]],
      link: "replay",
    },
    {
      detail: report.retraining_signal?.reason ?? "The replay checks freshness, absent inputs and feature shift at the current clock.",
      rows: [["Freshness", report.freshness ? (report.freshness.warning ? "Overdue bins" : "On time") : "Unavailable"],
        ["Recent overdue bins", quantity(report.freshness?.recent_overdue_bins)],
        ["Lag-1 feature shift", percent(report.feature_shift?.relative_l1 == null ? null : report.feature_shift.relative_l1 * 100)],
        ["Review trigger", report.retraining_signal ? (report.retraining_signal.triggered ? "Raised" : "Clear") : "Unavailable"]],
      link: "replay",
    },
    {
      detail: fixture ? "The registered run fits synthetic residuals to exercise the release machinery. Historical replay fitting is a separate offline research run." : "Candidates are fitted offline on completed, nonoverlapping forecasts. The registry stores the package and training provenance.",
      rows: [["Candidate", candidate ? modelLabel(candidate.model_id) : "Awaiting registration"], ["Training run", candidate?.run_id ?? "Unavailable"],
        ["Fitted through", ny(candidate?.trained_through)], ["Evidence", scope]],
      link: "versions",
    },
    {
      detail: "The incumbent and candidate are scored against the same labels and horizons. The paired interval describes the difference in their cumulative WAPE.",
      rows: [["Evidence", scope], ["Paired origins", quantity(assessed?.origins)], ["Incumbent WAPE", percent(assessed?.active.wape)],
        ["Candidate WAPE", percent(assessed?.candidate.wape)], ["Paired 95% gain interval", interval ? `${interval[0].toFixed(4)} to ${interval[1].toFixed(4)} pp` : "Unavailable"]],
      link: "evaluation",
    },
    {
      detail: gateReason ?? "A historical release needs compatible independent outcomes and must satisfy the cumulative WAPE, regional error and latency gates.",
      rows: [["Latest evaluation", evaluation?.action ?? "Awaiting evaluation"], ["Evidence", scope],
        ["Label coverage", percent(evaluation?.details.evidence ? evaluation.details.evidence.complete_label_fraction * 100 : null)]],
      link: "evaluation",
    },
    {
      detail: fixture ? "The recording exercises rejection, promotion and rollback in a fixture registry. Frozen v4 remains the historical champion." : "Promotion or rollback changes the artifact for new forecast IDs. Previously issued paths retain their provenance.",
      rows: [["Active artifact", modelLabel(report.registry.active)], ["Latest decision", report.registry.last_decision?.action ?? "No decisions recorded"],
        ["Recorded decisions", decisions.length ? [...decisions].reverse().map(item => item.action).join(" → ") : "None"]],
      link: "versions",
    },
  ];
}

export default function LifecycleWorkflow({ report, open }: { report: Operations; open: (tab: EvidenceLink) => void }) {
  const [selected, setSelected] = useState(0);
  const evidence = stageEvidence(report)[selected];
  const fixture = report.scope === "fixture";
  const evidenceLink = evidence.link;
  const destination = evidence.link === "evaluation" ? "Paired evaluation" : evidence.link === "replay" ? "Replay timeline" : "Versions";

  return (
    <section aria-labelledby="workflow-title" className="grid gap-5 border-b border-white/10 px-4 py-6 sm:px-6 xl:px-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h3 id="workflow-title" className="display text-2xl leading-tight sm:text-3xl">ML lifecycle workflow</h3>
          <p className="mt-1 text-sm/6 text-chalk/75">Select a stage to inspect its evidence.</p>
        </div>
        <p className={`text-xs font-medium ${fixture ? "text-signal-lt" : "text-volt"}`}>
          {report.source === "recorded_demo" ? "Recorded replay" : "Local replay ledger"}{fixture && " · Synthetic release decisions"}
        </p>
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
        <ol aria-label="Lifecycle stages" className="intel-stage-grid">
          {stages.map(({ label, note, icon: Icon }, index) => (
            <li key={label} className="intel-stage-item">
              <button type="button" title={note} aria-pressed={index === selected} aria-controls="lifecycle-evidence"
                className="intel-stage-button group" onClick={() => setSelected(index)}>
                <span className="flex items-center justify-between gap-2" aria-hidden="true">
                  <span className={`mono-num text-[10px] ${index < 3 ? "text-volt" : index < 5 ? "text-acid" : "text-signal-lt"}`}>{String(index + 1).padStart(2, "0")}</span>
                  <Icon size={14} strokeWidth={1.7} className="text-chalk/70 group-hover:text-chalk" />
                </span>
                <span className="mt-1.5 block text-xs/4 font-semibold text-chalk sm:text-sm/5">{label}</span>
                <span className="mt-1 hidden text-[11px]/4 text-chalk/65 sm:block">{note}</span>
              </button>
            </li>
          ))}
        </ol>
        <div id="lifecycle-evidence" role="region" aria-label="Lifecycle stage evidence" aria-live="polite"
          className="min-w-0 border border-white/12 border-t-signal/70 bg-graphite p-4 sm:p-5">
          <h4 className="display text-2xl leading-tight">{stages[selected].label}</h4>
          <p className="mt-2 text-sm/6 text-chalk/75">{evidence.detail}</p>
          <dl className="mt-3 divide-y divide-white/10 border-y border-white/10">
            {evidence.rows.map(([label, value]) => (
              <div key={label} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)] gap-3 py-2 text-xs/5 sm:text-sm/5">
                <dt className="text-chalk/70">{label}</dt>
                <dd className="break-words text-right text-chalk">{value}</dd>
              </div>
            ))}
          </dl>
          {evidenceLink && <button type="button" className={`${control} mt-3 inline-flex items-center gap-2`}
            onClick={() => open(evidenceLink)}>Open {destination}<ArrowRight aria-hidden="true" size={14} /></button>}
        </div>
      </div>
    </section>
  );
}
