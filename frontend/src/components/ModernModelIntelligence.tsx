import { useEffect, useState } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { CalendarClock, Database, GitBranch, ShieldCheck } from "lucide-react";
import { Ch } from "@/components/ui";
import { api } from "@/lib/data";

type Monitor = {
  status: string;
  model_version: string;
  latest_eligible_tlc_month: string;
  latest_eligible_tlc_available_at: string;
  input_snapshot_sha256: string;
  independent_release_gate: "pending";
  issued: number;
  scored: number;
  awaiting_outcomes: number;
  excluded: number;
  metrics: { points: number; actual: number; wape_pct: number | null; mae: number; bias: number } | null;
};

const research = "https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/tree/urbanflow-2-research-review/experiments/modern_forecasting/distance";
const stages = [
  { icon: Database, title: "Monthly TLC snapshots", text: "Archive each published revision by checksum. Only versions available at issuance can supply seasonal profiles." },
  { icon: CalendarClock, title: "Direct forecasts", text: "Frozen borough and distance routing estimates 262 zone counts. Those counts sum to 30 regions, five boroughs and the city." },
  { icon: GitBranch, title: "Prospective monitoring", text: "Archive a next-day forecast before outcomes exist. Score against a later eligible outcome version without changing the issued path." },
  { icon: ShieldCheck, title: "Independent release gate", text: "November 2026–January 2027 are reserved for independent evaluation. The modern registry holds the frozen experimental artifact." },
];

const localDate = (iso: string) => new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium", timeZone: "America/New_York",
}).format(new Date(iso));

export default function ModernModelIntelligence() {
  const reduce = useReducedMotion();
  const [monitor, setMonitor] = useState<Monitor>();
  const [unavailable, setUnavailable] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    api<Monitor>("/modern/monitoring", { signal: abort.signal }).then(setMonitor).catch(() => {
      if (!abort.signal.aborted) setUnavailable(true);
    });
    return () => abort.abort();
  }, []);

  return (
    <section id="modern-intelligence" aria-labelledby="modern-intelligence-title"
      className="scroll-mt-36 border-t border-white/12 bg-obsidian px-4 py-8 sm:px-8">
      <Ch index="TLC" label="Modern model family" tone="signal" />
      <h2 id="modern-intelligence-title" className="display mt-3 text-3xl leading-tight sm:text-4xl">Modern TLC experiment</h2>
      <p className="mt-3 max-w-3xl text-sm/6 text-chalk/80">
        Calendar and published taxi profiles support starts from today through six months ahead.
        This model has its own registry, official TLC zone geography and point forecasts.
      </p>
      <ol className="mt-6 grid gap-px border border-white/12 bg-white/12 sm:grid-cols-2 xl:grid-cols-4" aria-label="Modern forecasting stages">
        {stages.map(({ icon: Icon, title, text }, index) => (
          <motion.li key={title} initial={reduce ? false : { opacity: 0, y: 8 }} whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }} transition={{ duration: reduce ? 0 : 0.28, delay: reduce ? 0 : index * 0.025 }}
            className="bg-graphite p-4 transition-colors hover:bg-[#24272c]">
            <Icon size={18} className="text-volt" aria-hidden="true" />
            <h3 className="display mt-3 text-xl">{title}</h3>
            <p className="mt-1.5 text-sm/6 text-chalk/75">{text}</p>
          </motion.li>
        ))}
      </ol>
      <div className="mt-6 grid gap-px border border-white/12 bg-white/12 lg:grid-cols-2">
        <div className="bg-graphite p-4 sm:p-5">
          <h3 className="display text-2xl">Development evidence</h3>
          <p className="mt-2 text-sm/6 text-chalk/80">
            The routed model scored <strong>31.30% WAPE</strong> versus <strong>32.06%</strong> for the prior-year profile
            on rolling 262-zone development forecasts. Fixed-vintage WAPE was 31.64% versus 32.04%.
          </p>
          <p className="mt-2 text-sm/6 text-chalk/75">
            These May–October 2026 results informed routing and use a different geography from the v4 benchmark.
            The independent gate remains pending, including review of accuracy by borough. Prediction intervals are unavailable.
          </p>
          <a href={research} className="mt-3 inline-block text-sm text-volt underline-offset-4 hover:underline">Read the modern research protocol</a>
        </div>
        <div className="bg-graphite p-4 sm:p-5">
          <h3 className="display text-2xl">Freshness and future outcomes</h3>
          {monitor ? <>
            <dl className="mt-2 divide-y divide-white/10 text-sm">
              {[
                ["Latest eligible TLC month", monitor.latest_eligible_tlc_month],
                ["Available to this snapshot", localDate(monitor.latest_eligible_tlc_available_at)],
                ["Model version", monitor.model_version],
                ["Independent gate", "Pending"],
                ["Archived next-day forecasts", monitor.issued],
                ["Awaiting released outcomes", monitor.awaiting_outcomes],
                ["Scored next-day forecasts", monitor.scored],
                ["Excluded forecasts", monitor.excluded],
              ].map(([label, value]) => (
                <div key={label} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 py-1.5">
                  <dt className="text-chalk/75">{label}</dt><dd className="mono-num text-chalk">{value}</dd>
                </div>
              ))}
            </dl>
            {monitor.metrics ? (
              <p className="mt-3 text-sm/6 text-chalk/75">
                Experimental monitoring · {monitor.metrics.points.toLocaleString()} scored points · MAE {monitor.metrics.mae.toFixed(2)}
                {monitor.metrics.wape_pct !== null && <> · WAPE {monitor.metrics.wape_pct.toFixed(2)}%</>}
              </p>
            ) : (
              <p className="mt-3 text-sm/6 text-chalk/75">
                {monitor.status === "archive_unconfigured"
                  ? "This instance serves the frozen bundle. Configure a monitoring archive to view prospective counts."
                  : "Prospective accuracy will appear after eligible TLC outcomes are published."}
              </p>
            )}
            <details className="mt-3 text-xs text-steel">
              <summary className="cursor-pointer text-volt hover:underline">Input snapshot SHA-256</summary>
              <p className="mt-1 break-all font-mono text-chalk/75">{monitor.input_snapshot_sha256}</p>
            </details>
          </> : (
            <p className="mt-3 text-sm/6 text-chalk/75" role="status">
              {unavailable ? "Current monitoring data is unavailable." : "Loading the frozen registry and monitoring archive…"}
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
