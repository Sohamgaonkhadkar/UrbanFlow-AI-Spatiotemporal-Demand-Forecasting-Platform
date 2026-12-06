import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ArrowUpRight } from "lucide-react";
import { useApp } from "@/components/ui";
import { regionById } from "@/lib/data";
import { horizonLabel, modelLabel, percent, type Benchmark, type Decision } from "./types";

export const control = "min-h-10 border border-white/15 px-3 py-2 text-xs text-chalk transition-colors hover:border-signal/70";
const selectedControl = `${control} aria-pressed:border-signal aria-pressed:bg-signal/10 aria-pressed:text-signal`;

export function AssessmentPicker({ choices, active, change }: {
  choices: Decision[];
  active: Decision | null;
  change: (id: number) => void;
}) {
  if (choices.length < 2) return null;
  return (
    <label className="grid max-w-full gap-2 text-xs text-steel">
      Release evaluation
      <select aria-label="Release evaluation" value={active?.id ?? ""} onChange={e => change(Number(e.target.value))}
        className="min-h-10 max-w-full border border-white/15 bg-obsidian px-3 py-2 text-sm text-chalk [color-scheme:dark]">
        {choices.map(item => <option key={item.id} value={item.id}>{modelLabel(item.model_id)} · {item.action}</option>)}
      </select>
    </label>
  );
}

export function EvaluationPanel({ benchmark, decision, startWithRelease }: { benchmark?: Benchmark; decision: Decision | null; startWithRelease: boolean }) {
  const [source, setSource] = useState<"benchmark" | "release">(startWithRelease ? "release" : "benchmark");
  const [view, setView] = useState<"cumulative" | "individual">("cumulative");
  const metrics = decision?.details.metrics;
  const release = source === "release";
  const values: {lead: number; champion: number | null; challenger?: number | null}[] | undefined = release
    ? metrics?.by_horizon?.map(x => ({ lead: x.steps * 15, champion: x[view].active, challenger: x[view].candidate }))
    : benchmark?.horizons.map(x => ({ lead: x.steps * 15, champion: x[view] }));
  const interval = metrics?.paired_gain_95ci;
  const gain = metrics?.active.wape != null && metrics?.candidate.wape != null
    ? metrics.active.wape - metrics.candidate.wape : null;

  return (
    <div className="grid gap-7">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h3 className="display text-2xl">Forecast error by horizon</h3>
          <p className="mt-3 text-xs text-steel">
            {release ? (decision?.details.evidence?.kind === "synthetic_fixture" ? "Synthetic release experiment" : "Candidate holdout") : `${benchmark?.period ?? "June 2016"} · Frozen historical benchmark`}
            {" · "}{release ? metrics?.origins : benchmark?.origins} origins
          </p>
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Evaluation evidence">
          <button className={selectedControl} type="button" aria-pressed={!release} onClick={() => setSource("benchmark")}>Historical benchmark</button>
          <button className={selectedControl} type="button" aria-pressed={release} disabled={!metrics}
            onClick={() => setSource("release")}>Release experiment</button>
        </div>
      </div>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Forecast horizon metric">
        <button className={selectedControl} type="button" aria-pressed={view === "cumulative"} onClick={() => setView("cumulative")}>Cumulative WAPE</button>
        <button className={selectedControl} type="button" aria-pressed={view === "individual"} onClick={() => setView("individual")}>Individual-step WAPE</button>
      </div>
      <div className="grid gap-3">
        <p className="text-xs text-steel">{view === "cumulative" ? "Error across all steps through each lead. Lower WAPE is better." : "Error at each lead alone. Lower WAPE is better."}</p>
        {values?.length ? (
          <div className="h-58 min-w-0 border-b border-white/10 pb-2 sm:h-67" aria-label="Forecast WAPE line chart">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={values} margin={{ left: 0, right: 17, top: 9, bottom: 2 }}>
                <CartesianGrid vertical={false} stroke="var(--color-metal)" />
                <XAxis dataKey="lead" type="number" domain={[15, 720]} ticks={[15, 180, 360, 540, 720]} minTickGap={16}
                  tickFormatter={n => horizonLabel(n / 15)} tick={{ fill: "var(--color-steel)", fontSize: 11 }} />
                <YAxis width={39} tickFormatter={n => `${n}%`} tick={{ fill: "var(--color-steel)", fontSize: 11 }} />
                <Tooltip labelFormatter={value => horizonLabel(Number(value) / 15)}
                  formatter={value => percent(Number(value))}
                  contentStyle={{ background: "var(--color-graphite)", border: "1px solid var(--color-metal)", fontSize: 12 }} />
                <Legend iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
                <Line type="linear" dataKey="champion" name={release ? "Incumbent" : "Frozen v4"}
                  stroke="var(--color-volt)" strokeWidth={2} dot={!release} isAnimationActive={false} />
                {release && <Line type="linear" dataKey="challenger" name="Challenger"
                  stroke="var(--color-signal)" strokeWidth={2} dot={false} isAnimationActive={false} />}
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : <p className="border-y border-white/10 py-6 text-sm text-steel">This run does not include horizon-level measurements.</p>}
        {values?.length ? <details className="text-xs">
          <summary className="cursor-pointer text-volt">View horizon values</summary>
          <table className="mt-2 w-full text-left">
            <thead><tr><th>Lead</th><th>{release ? "Incumbent" : "Frozen v4"}</th>{release && <th>Challenger</th>}</tr></thead>
            <tbody>{values.map(value => <tr key={value.lead} className="border-t border-white/10">
              <th scope="row" className="py-1 font-normal">{horizonLabel(value.lead / 15)}</th>
              <td>{percent(value.champion)}</td>{release && <td>{percent(value.challenger)}</td>}
            </tr>)}</tbody>
          </table>
        </details> : null}
        {!release && benchmark && <p className="text-xs text-steel">
          12-hour cumulative WAPE 95% bootstrap interval {percent(benchmark.wape_95ci[0])}–{percent(benchmark.wape_95ci[1])}.
        </p>}
      </div>
      {decision && metrics && (
        <div className="grid gap-4 border-t border-white/10 pt-6 sm:grid-cols-[1fr_1fr]">
          <div>
            <h3 className="display text-2xl">Paired release decision</h3>
            <p className="mt-3 text-sm text-chalk">{modelLabel(decision.model_id)} · <span className="text-signal">{decision.action}</span></p>
            <p className="mt-2 text-xs text-steel">{decision.details.evidence?.kind === "synthetic_fixture" ? "Synthetic release experiment. This result describes a test of the release policy." : "Later holdout evaluation."}</p>
            <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-steel">
              {decision.details.reasons.slice(0, 2).map(reason => <li key={reason}>{reason}</li>)}
            </ul>
            {decision.details.reasons.length > 2 && <details className="mt-2 text-xs">
              <summary className="cursor-pointer text-volt">All evaluation reasons</summary>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-steel">{decision.details.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>
            </details>}
          </div>
          <div className="border-l border-white/10 pl-4">
            <p className="stencil">12-hour cumulative gain</p>
            <p className="mono-num mt-2 text-2xl text-acid">{gain == null ? "—" : `${gain > 0 ? "+" : ""}${gain.toFixed(2)} pp`}</p>
            {interval && <GainInterval interval={interval} gain={gain} />}
            <p className="mt-2 text-xs text-steel">Positive gain means the challenger reduced error.</p>
            <ScoreBars active={metrics.active.wape} candidate={metrics.candidate.wape} />
          </div>
        </div>
      )}
    </div>
  );
}

function GainInterval({ interval: [low, high], gain }: { interval: [number, number]; gain: number | null }) {
  const min = Math.min(0, low, gain ?? 0);
  const max = Math.max(0, high, gain ?? 0);
  const position = (v: number) => 100 * (v - min) / (max - min || 1);
  return <div className="mt-2">
    <p className="text-xs text-steel">Paired 95% interval {low.toFixed(2)} to {high.toFixed(2)} pp</p>
    <div className="relative mt-2 h-4" aria-hidden="true">
      <span className="absolute inset-x-0 top-1.5 h-px bg-white/15" />
      <span className="absolute top-0 h-3 w-px bg-steel" style={{left: `${position(0)}%`}} />
      <span className="absolute top-1 h-1.5 bg-acid/55" style={{left: `${position(low)}%`, width: `${position(high)-position(low)}%`}} />
      {gain != null && <span className="absolute top-0.5 size-2 -translate-x-1/2 rounded-full bg-acid" style={{left: `${position(gain)}%`}} />}
    </div>
  </div>;
}

function ScoreBars({active, candidate}: {active: number | null; candidate: number | null}) {
  const maximum = Math.max(1, active ?? 0, candidate ?? 0);
  return <div className="mt-4 grid gap-2" aria-label="Cumulative WAPE comparison">
    {([["Incumbent",active,"bg-volt"],["Challenger",candidate,"bg-signal"]] as const).map(([name,value,ink]) => (
      <div className="grid grid-cols-[5rem_1fr_4rem] items-center gap-2 text-xs" key={name}>
        <span className="text-steel">{name}</span>
        <span className="h-1.5 bg-metal"><span className={`block h-full ${ink}`} style={{width:`${100*(value ?? 0)/maximum}%`}} /></span>
        <span className="mono-num text-right text-chalk">{percent(value)}</span>
      </div>
    ))}
  </div>;
}

export function RegionalPanel({ decision }: { decision: Decision | null }) {
  const [region, setActive] = useState(15);
  const { go, setRegion } = useApp();
  const regions = decision?.details.metrics?.regions ?? [];
  const selected = regions.find(item => item.region === region);
  if (!regions.length) return <p className="py-7 text-sm text-steel">Regional results appear after a paired release evaluation.</p>;
  return (
    <div className="grid gap-5">
      <div>
        <h3 className="display text-2xl">Regional 12-hour WAPE</h3>
        <p className="mt-3 text-xs text-steel">{decision?.details.evidence?.kind === "synthetic_fixture" ? "Synthetic release experiment" : "Later holdout"} · {regions.length} regions</p>
      </div>
      <div className="grid grid-cols-6 gap-1.5 min-[460px]:grid-cols-10 xl:grid-cols-15" role="group" aria-label="Region scores">
        {regions.map(item => {
          const delta = item.active.wape == null || item.candidate.wape == null ? null : item.active.wape - item.candidate.wape;
          const tone = delta == null ? "text-steel" : delta >= 0 ? "text-volt" : "text-signal";
          return <button key={item.region} type="button" aria-pressed={item.region === region}
            aria-label={`Region ${item.region} · ${regionById(item.region)?.name ?? "NYC"}`}
            onClick={() => setActive(item.region)}
            className={`mono-num min-h-10 border border-white/10 bg-graphite text-xs aria-pressed:border-signal aria-pressed:bg-signal/10 ${tone}`}>
            {String(item.region).padStart(2,"0")}
          </button>;
        })}
      </div>
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-steel"><span><span className="text-volt">Blue</span> · challenger WAPE stayed level or fell</span><span><span className="text-signal">Orange</span> · challenger WAPE rose</span></p>
      {selected && <div className="border-t border-white/10 pt-5" aria-live="polite">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="stencil">Region {selected.region}</p>
            <p className="mt-1 text-lg text-chalk">{regionById(selected.region)?.name ?? "NYC region"}</p>
          </div>
          <button type="button" className={`${control} inline-flex items-center gap-2`}
            onClick={() => { setRegion(selected.region); go("explorer"); }}>
            Open City Explorer <ArrowUpRight size={14} aria-hidden="true" />
          </button>
        </div>
        <ScoreBars active={selected.active.wape} candidate={selected.candidate.wape} />
        <p className="mt-2 text-xs text-steel">{selected.active.observations.toLocaleString()} paired forecast points</p>
      </div>}
    </div>
  );
}
