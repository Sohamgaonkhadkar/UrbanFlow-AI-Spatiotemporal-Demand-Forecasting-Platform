import { useEffect, useState } from "react";
import { Activity, ArrowRight, Check, Clock3, Database, GitPullRequest, History, RotateCcw, ShieldCheck } from "lucide-react";

import { api, nyShort } from "@/lib/data";
import { AssessmentPicker, control, EvaluationPanel, RegionalPanel } from "./operations/EvaluationPanel";
import { modelLabel, percent, type Decision, type Operations, type ReplayEvent } from "./operations/types";

const tabs = [
  ["replay", "Replay", Clock3],
  ["evaluation", "Evaluation", Activity],
  ["regions", "Regions", Database],
  ["versions", "Versions", History],
] as const;
type Tab = typeof tabs[number][0];
const eventIcons = {
  issued: Activity, delayed: Clock3, scored: Check, rejected: GitPullRequest,
  promoted: ShieldCheck, rollback: RotateCcw,
};

function clock(value: string | null | undefined) {
  return value ? nyShort(new Date(value)) : "Replay time unavailable";
}

function Monitoring({ report }: { report: Operations }) {
  const freshness = report.freshness;
  const missing = report.missingness;
  const shift = report.feature_shift;
  const observed = report.observed_error;
  const items = [
    ["Data freshness", freshness ? (freshness.warning ? `${freshness.recent_overdue_bins} recent overdue bins` : "On time") : "Awaiting replay clock", freshness?.warning],
    ["Missing observations", missing ? `${missing.missing} of ${missing.expected.toLocaleString()} bins` : "Awaiting replay clock", Boolean(missing?.missing)],
    ["Lag-1 feature shift", shift?.relative_l1 != null ? percent(100 * shift.relative_l1) : "Insufficient history", shift?.warning],
    ["Latest outcome coverage", observed ? percent(100 * observed.label_fraction) : "No forecasts yet", false],
  ] as const;
  return (
    <dl className="grid grid-cols-2 divide-y divide-white/10 border-y border-white/10 sm:grid-cols-4 sm:divide-y-0">
      {items.map(([label, value, warning]) => (
        <div key={label} className="px-3 py-3 sm:border-r sm:border-white/10 sm:last:border-r-0">
          <dt className="text-xs text-steel">{label}</dt>
          <dd className={`mono-num mt-1 text-xs sm:text-sm ${warning ? "text-signal" : "text-chalk"}`}>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function ReplayPanel({ report, review }: { report: Operations; review: (id: number) => void }) {
  const events = [...(report.timeline ?? [])].reverse();
  const [eventId, setEventId] = useState<string>();
  const selected = events.find(event => event.id === eventId) ?? events.find(event => event.kind === "rollback") ?? events[0];
  const Icon = selected ? eventIcons[selected.kind] : Clock3;
  const evaluation = report.registry.history?.find(item => item.id === selected?.decision_id);
  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="display text-2xl">Replay timeline</h3>
        <p className="stencil">New York time · {clock(report.as_of)}</p>
      </div>
      {events.length ? (
        <div className="grid gap-4 md:grid-cols-[minmax(240px,0.85fr)_minmax(0,1.15fr)]">
          <ol className="max-h-44 overflow-y-auto border-y border-white/10 pr-2 md:max-h-77" aria-label="Replay events, newest first">
            {events.map(event => {
              const EventIcon = eventIcons[event.kind];
              return (
                <li key={event.id} className="border-b border-white/8 last:border-b-0">
                  <button type="button" onClick={() => setEventId(event.id)}
                    aria-pressed={selected?.id === event.id}
                    className="group grid min-h-11 w-full grid-cols-[1.25rem_1fr_auto] items-center gap-2 border-l-2 border-transparent px-2 text-left hover:bg-white/5 aria-pressed:border-signal aria-pressed:bg-signal/8">
                    <EventIcon aria-hidden="true" size={14} className="text-steel group-aria-pressed:text-signal" />
                    <span className="text-xs text-chalk sm:text-sm">{event.title}</span>
                    <span className="text-right text-[11px] text-steel">{clock(event.at)}</span>
                  </button>
                </li>
              );
            })}
          </ol>
          {selected && (
            <article aria-live="polite" className="min-w-0 border border-white/10 bg-graphite px-4 py-5 sm:px-6">
              <div className="flex items-center gap-3">
                <Icon size={20} className="text-signal" aria-hidden="true" />
                <p className="stencil">{clock(selected.at)}</p>
              </div>
              <p className="display mt-4 text-3xl text-chalk">{selected.title}</p>
              <EventDetail event={selected} decision={evaluation} />
              {evaluation?.details.metrics && (
                <button type="button" onClick={() => review(evaluation.id)}
                  className={`${control} mt-4 inline-flex items-center gap-2`}>
                  Inspect evaluation <ArrowRight size={14} aria-hidden="true" />
                </button>
              )}
              <details className="mt-4 break-all text-xs text-steel">
                <summary className="cursor-pointer text-volt">Event provenance</summary>
                <p className="mt-2">{selected.model_id ?? selected.forecast_id ?? selected.id}</p>
                {selected.recorded_at && <p>Database write {selected.recorded_at} UTC</p>}
              </details>
            </article>
          )}
        </div>
      ) : <p className="border-y border-white/10 py-7 text-sm text-steel">Events appear as the replay clock advances and forecasts are issued.</p>}
      <Monitoring report={report} />
    </div>
  );
}

function EventDetail({ event, decision }: { event: ReplayEvent; decision?: Decision }) {
  switch (event.kind) {
    case "issued": return <p className="mt-3 text-sm text-steel">{modelLabel(event.model_id ?? "")} issued a {event.steps ? event.steps * 15 : "—"}-minute forecast.</p>;
    case "delayed": return <p className="mt-3 text-sm text-steel">One required bin missed its scheduled close. {event.available_at ? `It became available at ${clock(event.available_at)}.` : "It is still unavailable at the replay clock."}</p>;
    case "scored": return <p className="mt-3 text-sm text-steel">All labels are available. <span className="mono-num text-chalk">{percent(event.metrics?.wape)}</span> WAPE across {event.metrics?.observations.toLocaleString()} forecast points.</p>;
    default: return <p className="mt-3 text-sm text-steel">{decision?.details.reasons[0] ?? "The active model pointer was updated in the replay registry."}</p>;
  }
}

function VersionPanel({report}: {report: Operations}) {
  const {registry, benchmark} = report;
  const calls = report.recorded_run?.http_verification?.calls;
  return <div className="grid gap-4">
    <h3 className="display text-2xl">Version history</h3>
    <p className="text-xs text-steel">Current registry champion and recent release decisions.</p>
    <div className="divide-y divide-white/10 border-y border-white/10">
      <details className="py-3">
        <summary className="cursor-pointer text-sm">{modelLabel(registry.active)} · Active replay champion</summary>
        <dl className="mt-2 grid min-w-0 gap-1 break-all text-xs text-steel">
          <dt>Model identifier</dt><dd className="font-mono text-chalk">{registry.active}</dd>
          <dt>Artifact SHA-256</dt><dd className="font-mono text-chalk">{registry.active_sha256}</dd>
          {benchmark && <><dt>Feature schema SHA-256 · frozen base</dt><dd className="font-mono text-chalk">{benchmark.provenance.feature_schema_sha256}</dd>
            <dt>Frozen training cutoff</dt><dd>{clock(benchmark.provenance.training_cutoff)} New York time</dd></>}
        </dl>
      </details>
      {registry.candidates.filter(candidate => candidate.model_id !== registry.active).map(candidate => (
        <details key={candidate.model_id} className="py-3">
          <summary className="cursor-pointer text-sm">{modelLabel(candidate.model_id)} · {candidate.decision ?? "registered"}</summary>
          <dl className="mt-2 grid min-w-0 gap-1 break-all text-xs text-steel">
            <dt>Model identifier</dt><dd className="font-mono text-chalk">{candidate.model_id}</dd>
            <dt>Artifact SHA-256</dt><dd className="font-mono text-chalk">{candidate.checksum}</dd>
            {candidate.run_id && <><dt>Training run</dt><dd className="font-mono text-chalk">{candidate.run_id}</dd></>}
            {candidate.trained_through && <><dt>Fitted through</dt><dd>{clock(candidate.trained_through)} New York time</dd></>}
          </dl>
        </details>
      ))}
      {registry.history?.map(item => (
        <details key={item.id} className="py-3">
          <summary className="cursor-pointer text-sm capitalize">{item.action} · {modelLabel(item.model_id)}</summary>
          <ul className="mt-2 list-disc pl-5 text-xs text-steel">{item.details.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>
          {item.details.evidence && <p className="mt-2 break-all font-mono text-xs text-steel">Evidence SHA-256 {item.details.evidence.data_fingerprint}</p>}
        </details>
      ))}
    </div>
    {calls?.length ? <details className="border-y border-white/10 py-3">
      <summary className="cursor-pointer text-sm text-volt">Replay API evidence</summary>
      <p className="mt-2 text-xs text-steel">Recorded from the ordinary single and batch prediction endpoints.</p>
      <ul className="mt-2 divide-y divide-white/10 break-all font-mono text-xs text-steel">
        {calls.map((call, index) => <li key={index} className="space-y-1 py-2">
          <p className="text-chalk">{call.forecast_id} · HTTP {call.status}{call.model_id ? ` · ${call.model_id}` : ""}</p>
          {call.artifact_sha256 && <p>Artifact {call.artifact_sha256}</p>}
          {call.predictions_sha256 && <p>Predictions {call.predictions_sha256}</p>}
          {call.detail && <p>{call.detail}</p>}
        </li>)}
      </ul>
    </details> : null}
  </div>;
}

export default function ModelOperations() {
  const [report, setReport] = useState<Operations>();
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [tab, setTab] = useState<Tab>("replay");
  const [decisionId, setDecisionId] = useState<number>();

  useEffect(() => {
    const controller = new AbortController();
    setError("");
    api<Operations>("/operations", {signal: controller.signal}).then(value => {if (!controller.signal.aborted) setReport(value);}).catch(failure => {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "Replay status is unavailable.");
    });
    return () => controller.abort();
  }, [revision]);

  const evaluation = report?.registry.latest_evaluation;
  const rolledBack = report?.registry.last_decision?.details.replaced === evaluation?.model_id;
  const choices = (report?.registry.history ?? []).filter(item => item.details.metrics);
  const selectedEvaluation = choices.find(item => item.id === decisionId) ?? evaluation ?? null;
  const recorded = report?.source === "recorded_demo";
  const empty = error.includes("ledger is not configured");

  return (
    <section className="mb-8 border-y border-white/12 bg-obsidian" aria-labelledby="operations-title">
      <div className="relative flex flex-wrap items-end justify-between gap-4 border-b border-white/10 px-4 py-5 sm:px-6">
        <div className="absolute inset-y-5 left-0 w-[2px] bg-signal" aria-hidden="true" />
        <div>
          <h2 id="operations-title" className="display text-4xl sm:text-5xl">Model <span className="accent">Operations</span></h2>
          <p className="mt-3 text-sm text-steel">{recorded ? "Recorded historical replay" : "Historical replay"}
            {report?.scope === "fixture" ? " · Synthetic release evaluations" : ""}</p>
        </div>
        {report && !recorded && <button className={control} type="button" onClick={() => setRevision(value => value + 1)}>Refresh replay status</button>}
      </div>
      {error ? (
        <div className="px-4 py-7 sm:px-6" role={empty ? "status" : "alert"}>
          <p className="text-sm text-chalk">{empty ? "No local replay session is configured." : error}</p>
          {empty && <p className="mt-2 text-xs text-steel">Historical benchmark metrics are available below.</p>}
          <button type="button" className={`${control} mt-3`} onClick={() => setRevision(value => value + 1)}>Try again</button>
        </div>
      ) : report ? (
        <>
          <div className="grid border-b border-white/10 sm:grid-cols-2">
            <div className="flex gap-3 px-4 py-4 sm:px-6">
              <ShieldCheck size={18} className="mt-1 shrink-0 text-acid" aria-hidden="true" />
              <div className="min-w-0">
                <p className="stencil">Replay champion</p>
                <p className="mt-1 truncate text-sm font-medium text-chalk">{modelLabel(report.registry.active)}</p>
                <p className="mt-1 text-xs text-steel">{report.latest_completed_error ? `Latest completed WAPE ${percent(report.latest_completed_error.metrics.wape)}` : "Awaiting forecast outcomes"}</p>
              </div>
            </div>
            <div className="flex gap-3 border-t border-white/10 px-4 py-4 sm:border-l sm:border-t-0 sm:px-6">
              <GitPullRequest size={18} className="mt-1 shrink-0 text-signal" aria-hidden="true" />
              <div className="min-w-0">
                <p className="stencil">Latest challenger</p>
                <p className="mt-1 truncate text-sm font-medium text-chalk">{evaluation ? modelLabel(evaluation.model_id) : "No evaluated candidate"}</p>
                <p className="mt-1 text-xs text-steel">{evaluation ? (rolledBack ? "Passed release gate · rolled back" : `Release gate · ${evaluation.action}`) : "Appears after a paired holdout evaluation"}</p>
              </div>
            </div>
          </div>
          <nav aria-label="Model operations views" className="grid grid-cols-4 border-b border-white/10 px-4 sm:flex sm:gap-7 sm:px-6">
            {tabs.map(([key, label, Icon]) => <button key={key} type="button"
              aria-pressed={key === tab}
              className="flex min-h-11 items-center justify-center gap-1.5 border-b-2 border-transparent px-1 text-xs text-steel transition-colors hover:text-chalk aria-pressed:border-signal aria-pressed:text-chalk sm:px-1.5"
              onClick={() => setTab(key)}><Icon size={14} aria-hidden="true" className="hidden text-signal min-[370px]:block" />{label}</button>)}
          </nav>
          <div className="min-w-0 px-4 py-6 sm:px-6">
            {(tab === "evaluation" || tab === "regions") && choices.length > 1 && <div className="mb-5">
              <AssessmentPicker choices={choices} active={selectedEvaluation} change={setDecisionId} />
            </div>}
            {tab === "replay" && <ReplayPanel report={report} review={id => {setDecisionId(id);setTab("evaluation");}} />}
            {tab === "evaluation" && <EvaluationPanel key={decisionId ?? "benchmark"} benchmark={report.benchmark} decision={selectedEvaluation} startWithRelease={decisionId !== undefined} />}
            {tab === "regions" && <RegionalPanel decision={selectedEvaluation} />}
            {tab === "versions" && <VersionPanel report={report} />}
          </div>
        </>
      ) : <p role="status" className="px-5 py-7 text-sm text-steel">Loading replay status…</p>}
    </section>
  );
}
