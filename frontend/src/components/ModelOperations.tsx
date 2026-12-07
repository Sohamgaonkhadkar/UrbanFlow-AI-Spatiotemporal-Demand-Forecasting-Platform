import { useEffect, useState } from "react";
import { Activity, ArrowRight, Check, Clock3, Database, GitPullRequest, History, RotateCcw, ShieldCheck } from "lucide-react";

import { api, modelMetrics, nyShort } from "@/lib/data";
import { control, EvaluationPanel, RegionalPanel } from "./operations/EvaluationPanel";
import LifecycleWorkflow from "./operations/LifecycleWorkflow";
import { modelLabel, percent, type Decision, type Operations, type ReplayEvent } from "./operations/types";

const tabs = [
  ["evaluation", "Evaluation", Activity],
  ["replay", "Replay", Clock3],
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

function HistoricalOverview() {
  const { period, origins, points, selected } = modelMetrics;
  const measures = [
    ["15-minute WAPE", selected.cumulative["1"].WAPE],
    ["12-hour cumulative WAPE", selected.primary.WAPE],
  ] as const;

  return (
    <section aria-labelledby="historical-benchmark-title" className="grid gap-5 border-y border-volt/25 bg-linear-to-r from-volt/9 to-graphite px-4 py-6 sm:px-6 xl:grid-cols-[1fr_minmax(360px,0.9fr)] xl:items-center xl:px-8">
      <div>
        <p className="text-sm font-medium text-volt">Held-out historical benchmark</p>
        <h3 id="historical-benchmark-title" className="display mt-2 text-3xl leading-tight text-chalk sm:text-4xl">{period} · Frozen v4</h3>
        <p className="mt-2 text-sm/6 text-chalk/80">{origins.toLocaleString()} forecast origins · {points.toLocaleString()} comparisons against observed trip counts</p>
      </div>
      <dl className="grid grid-cols-2 gap-3 sm:gap-5">
        {measures.map(([label, value]) => (
          <div key={label} className="border-l border-volt/35 pl-3 sm:pl-5">
            <dt className="min-h-10 text-sm/5 text-chalk/85 min-[480px]:min-h-0">{label}</dt>
            <dd className="mono-num mt-2 text-xl font-semibold leading-none text-chalk sm:text-3xl"><span>{value.toFixed(4)}</span><span className="ml-0.5 text-base text-volt sm:text-xl">%</span></dd>
          </div>
        ))}
      </dl>
    </section>
  );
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
    <dl className="grid grid-cols-2 gap-px border-y border-white/10 bg-white/10 lg:grid-cols-4">
      {items.map(([label, value, warning]) => (
        <div key={label} className="bg-obsidian px-3 py-3 sm:px-4">
          <dt className="text-sm/6 text-chalk/75">{label}</dt>
          <dd className={`mono-num mt-1 text-sm ${warning ? "text-signal" : "text-chalk"}`}>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function ReplayPanel({ report, review }: { report: Operations; review: (id: number) => void }) {
  const events = [...(report.timeline ?? [])].reverse();
  const fixture = report.scope === "fixture";
  const latest = report.registry.latest_evaluation;
  const rolledBack = report.registry.last_decision?.details.replaced === latest?.model_id;
  const [eventId, setEventId] = useState<string>();
  const selected = events.find(event => event.id === eventId) ?? events.find(event => event.kind === "rollback") ?? events[0];
  const Icon = selected ? eventIcons[selected.kind] : Clock3;
  const evaluation = report.registry.history?.find(item => item.id === selected?.decision_id);
  return (
    <div className="grid gap-5 sm:gap-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="display text-2xl leading-tight sm:text-3xl">Replay timeline</h3>
          <p className="mt-2 max-w-prose text-sm/6 text-chalk/75">{fixture
            ? `${report.source === "recorded_demo" ? "Recorded replay. " : ""}Observed trip counts drive historical forecasts. The label delay and release decisions are simulated.`
            : "Forecasts and release decisions from the local replay ledger."}</p>
        </div>
        <p className="text-sm/6 text-chalk/75">New York time · {clock(report.as_of)}</p>
      </div>
      <dl className="grid gap-4 border-y border-white/10 py-4 sm:grid-cols-2">
        <div>
          <dt className="text-sm text-chalk/75">{fixture ? "Demo registry champion" : "Replay champion"}</dt>
          <dd className="mt-1 text-base font-medium text-chalk">{modelLabel(report.registry.active)}</dd>
        </div>
        <div>
          <dt className="text-sm text-chalk/75">{fixture ? "Synthetic challenger" : "Latest challenger"}</dt>
          <dd className="mt-1 text-base font-medium text-chalk">{latest ? modelLabel(latest.model_id) : "Awaiting evaluation"}</dd>
          {latest && <dd className="mt-1 text-sm text-chalk/75">{rolledBack ? "Passed release gate · rolled back" : `Release gate · ${latest.action}`}</dd>}
        </div>
      </dl>
      {events.length ? (
        <div className="grid gap-4 md:grid-cols-[minmax(240px,0.85fr)_minmax(0,1.15fr)]">
          <ol className="max-h-44 overflow-y-auto border-y border-white/10 pr-2 md:max-h-77" aria-label="Replay events, newest first">
            {events.map(event => {
              const EventIcon = eventIcons[event.kind];
              return (
                <li key={event.id} className="border-b border-white/8 last:border-b-0">
                  <button type="button" onClick={() => setEventId(event.id)}
                    aria-pressed={selected?.id === event.id}
                    className="group grid min-h-12 w-full grid-cols-[1rem_1fr_minmax(0,auto)] items-center gap-2 border-l-2 border-transparent px-2 py-2 text-left hover:bg-white/5 aria-pressed:border-signal aria-pressed:bg-signal/8">
                    <EventIcon aria-hidden="true" size={14} className="text-steel group-aria-pressed:text-signal" />
                    <span className="text-sm text-chalk">{event.title}</span>
                    <span className="text-right text-xs/5 text-chalk/75 sm:text-sm">{clock(event.at)}</span>
                  </button>
                </li>
              );
            })}
          </ol>
          {selected && (
            <article aria-live="polite" className="min-w-0 border border-white/10 bg-graphite px-4 py-5 sm:px-6">
              <div className="flex items-center gap-3">
                <Icon size={20} className="text-signal" aria-hidden="true" />
                <p className="text-sm text-chalk/75">{clock(selected.at)}{fixture && selected.kind === "delayed" && " · Simulated delay"}{fixture && ["promoted", "rejected", "rollback"].includes(selected.kind) && " · Synthetic release demo"}</p>
              </div>
              <p className="display mt-4 text-3xl text-chalk">{selected.title}</p>
              <EventDetail event={selected} decision={evaluation} />
              {evaluation?.details.metrics && (
                <button type="button" onClick={() => review(evaluation.id)}
                  className={`${control} mt-4 inline-flex items-center gap-2`}>
                  Inspect evaluation <ArrowRight size={14} aria-hidden="true" />
                </button>
              )}
              <details className="mt-4 break-all text-sm/6 text-chalk/75">
                <summary className="cursor-pointer text-volt">Event provenance</summary>
                <p className="mt-2">{selected.model_id ?? selected.forecast_id ?? selected.id}</p>
                {selected.recorded_at && <p>Database write {selected.recorded_at} UTC</p>}
              </details>
            </article>
          )}
        </div>
      ) : <p className="border-y border-white/10 py-7 text-sm/6 text-chalk/75">Events appear as the replay clock advances and forecasts are issued.</p>}
      <Monitoring report={report} />
    </div>
  );
}

function EventDetail({ event, decision }: { event: ReplayEvent; decision?: Decision }) {
  switch (event.kind) {
    case "issued": return <p className="mt-3 text-sm/6 text-chalk/75">{modelLabel(event.model_id ?? "")} issued a {event.steps ? event.steps * 15 : "—"}-minute forecast.</p>;
    case "delayed": return <p className="mt-3 text-sm/6 text-chalk/75">One required bin missed its scheduled close. {event.available_at ? `It became available at ${clock(event.available_at)}.` : "It is still unavailable at the replay clock."}</p>;
    case "scored": return <p className="mt-3 text-sm/6 text-chalk/75">All labels are available. <span className="mono-num text-chalk">{percent(event.metrics?.wape)}</span> WAPE across {event.metrics?.observations.toLocaleString()} forecast points.</p>;
    default: return <p className="mt-3 text-sm/6 text-chalk/75">{decision?.details.reasons[0] ?? "The active model pointer was updated in the replay registry."}</p>;
  }
}

function VersionPanel({report}: {report: Operations}) {
  const {registry, benchmark} = report;
  const calls = report.recorded_run?.http_verification?.calls;
  return <div className="grid gap-4">
    <h3 className="display text-2xl">Version history</h3>
    <p className="text-sm/6 text-chalk/75">{report.scope === "fixture"
      ? "Replay registry artifacts and decisions from the synthetic release demo."
      : "Current registry champion and recent release decisions."}</p>
    <div className="divide-y divide-white/10 border-y border-white/10">
      <details className="py-3">
        <summary className="cursor-pointer text-sm">{modelLabel(registry.active)} · Active replay champion</summary>
        <dl className="mt-2 grid min-w-0 gap-1 break-all text-sm/6 text-chalk/75">
          <dt>Model identifier</dt><dd className="font-mono text-chalk">{registry.active}</dd>
          <dt>Artifact SHA-256</dt><dd className="font-mono text-chalk">{registry.active_sha256}</dd>
          {benchmark && <><dt>Feature schema SHA-256 · frozen base</dt><dd className="font-mono text-chalk">{benchmark.provenance.feature_schema_sha256}</dd>
            <dt>Frozen training cutoff</dt><dd>{clock(benchmark.provenance.training_cutoff)} New York time</dd></>}
        </dl>
      </details>
      {registry.candidates.filter(candidate => candidate.model_id !== registry.active).map(candidate => (
        <details key={candidate.model_id} className="py-3">
          <summary className="cursor-pointer text-sm">{modelLabel(candidate.model_id)} · {candidate.decision ?? "registered"}</summary>
          <dl className="mt-2 grid min-w-0 gap-1 break-all text-sm/6 text-chalk/75">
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
          <ul className="mt-2 list-disc pl-5 text-sm/6 text-chalk/75">{item.details.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>
          {item.details.evidence && <p className="mt-2 break-all font-mono text-sm/6 text-chalk/75">Evidence SHA-256 {item.details.evidence.data_fingerprint}</p>}
        </details>
      ))}
    </div>
    {calls?.length ? <details className="border-y border-white/10 py-3">
      <summary className="cursor-pointer text-sm text-volt">Replay API evidence</summary>
      <p className="mt-2 text-sm/6 text-chalk/75">Recorded from the ordinary single and batch prediction endpoints.</p>
      <ul className="mt-2 divide-y divide-white/10 break-all font-mono text-sm/6 text-chalk/75">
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
  const [tab, setTab] = useState<Tab>("evaluation");
  const [showRelease, setShowRelease] = useState(false);
  const [decisionId, setDecisionId] = useState<number>();

  useEffect(() => {
    const controller = new AbortController();
    setError("");
    api<Operations>("/operations", { signal: controller.signal })
      .then(value => { if (!controller.signal.aborted) setReport(value); })
      .catch(failure => {
        if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "Replay status is unavailable.");
      });
    return () => controller.abort();
  }, [revision]);

  const choices = (report?.registry.history ?? []).filter(item => item.details.metrics);
  const selectedEvaluation = choices.find(item => item.id === decisionId) ?? report?.registry.latest_evaluation ?? null;
  const recorded = report?.source === "recorded_demo";
  const empty = error.includes("ledger is not configured");

  return (
    <section id="model-operations" className="mb-8 scroll-mt-36 border-y border-white/12 bg-obsidian" aria-labelledby="operations-title">
      <div className="relative flex flex-wrap items-center justify-between gap-4 px-4 py-5 sm:px-6 xl:px-8">
        <div className="absolute inset-y-5 left-0 w-[2px] bg-signal" aria-hidden="true" />
        <h2 id="operations-title" className="display text-[clamp(1.75rem,8vw,2.25rem)] leading-tight sm:text-5xl">Model <span className="accent">Operations</span></h2>
        {report && !recorded && <button className={control} type="button" onClick={() => setRevision(value => value + 1)}>Refresh replay status</button>}
      </div>
      <HistoricalOverview />
      {report && !error && <LifecycleWorkflow report={report} open={view => {
        setTab(view);
        if (view === "evaluation") setShowRelease(true);
        document.getElementById(`operations-view-${view}`)?.focus({ preventScroll: true });
        document.getElementById("operations-views")?.scrollIntoView();
      }} />}
      <nav id="operations-views" aria-label="Model operations views" className="grid scroll-mt-36 grid-cols-4 border-b border-white/10 px-4 sm:flex sm:gap-6 sm:px-6 xl:px-8">
        {tabs.map(([key, label, Icon]) => (
          <button id={`operations-view-${key}`} key={key} type="button" aria-pressed={key === tab}
            className="flex min-h-12 items-center justify-center gap-2 border-b-2 border-transparent px-1 text-sm text-chalk/75 transition-colors hover:text-chalk aria-pressed:border-signal aria-pressed:text-chalk sm:px-2"
            onClick={() => { setTab(key); if (key === "evaluation") setShowRelease(false); }}>
            <Icon size={15} aria-hidden="true" className="hidden text-signal-lt sm:block" />{label}
          </button>
        ))}
      </nav>
      <div className="min-w-0 px-4 py-6 sm:px-6 sm:py-8 xl:px-8">
        {tab === "evaluation" ? (
          <EvaluationPanel decision={error ? null : selectedEvaluation} choices={choices}
            release={showRelease && Boolean(selectedEvaluation) && !error} changeSource={setShowRelease} changeDecision={setDecisionId} />
        ) : error ? (
          <div role={empty ? "status" : "alert"}>
            <p className="text-sm/6 text-chalk">{empty ? "No local replay session is configured." : error}</p>
            <button type="button" className={`${control} mt-3`} onClick={() => setRevision(value => value + 1)}>Try again</button>
          </div>
        ) : report ? (
          <>
            {tab === "replay" && <ReplayPanel report={report} review={id => { setDecisionId(id); setShowRelease(true); setTab("evaluation"); }} />}
            {tab === "regions" && <RegionalPanel decision={selectedEvaluation} choices={choices} changeDecision={setDecisionId} />}
            {tab === "versions" && <VersionPanel report={report} />}
          </>
        ) : <p role="status" className="py-3 text-sm/6 text-chalk/75">Loading replay status…</p>}
      </div>
    </section>
  );
}
