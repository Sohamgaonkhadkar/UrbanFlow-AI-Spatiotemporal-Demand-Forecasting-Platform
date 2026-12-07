import ModelOperations from "@/components/ModelOperations";
import { Ch, UrbanFlowMark, useApp } from "@/components/ui";
import { modelInfo, modelMetrics } from "@/lib/data";
import { PageHead } from "@/pages/ForecastStudio";
import { motion, useReducedMotion } from "framer-motion";
import { ArrowDown, CloudRain, Database, GitBranch, Layers, RotateCcw, Sparkles } from "lucide-react";

function ForecastPipeline({ featureCount, weather }: { featureCount: number; weather: boolean }) {
  const reducedMotion = useReducedMotion();
  const stages = [
    { title: "Retained Yellow Taxi trips", detail: "Filter completed trips using pickup and drop-off coordinates, final fare, and distance.", Icon: Database },
    { title: "Frozen spatial assignment", detail: "Scale pickup longitude and latitude with the fitted scaler. Assign each pickup to the nearest of 30 fixed K-means centers.", Icon: GitBranch },
    { title: "15-minute regional counts", detail: "Count retained trips by pickup quarter across all 30 regions. Replay uses finalized bins with a source availability time.", Icon: Layers },
    { title: `${featureCount} Fitted Features`, detail: "Generate causal lags, rolling statistics, cyclical time and calendar features from the preceding 1,536 bins. Use the packaged feature order.", Icon: Sparkles },
    { title: "Joint recursive inference", detail: "Predict all 30 regions with XGBoost and the training-only calendar profile. Feed the blended counts into the next 15-minute step, up to 48 steps.", Icon: RotateCcw },
  ];

  return (
    <section aria-labelledby="pipeline-title" className="bg-obsidian px-4 py-7 sm:px-8">
      <h2 id="pipeline-title" className="display text-3xl leading-tight sm:text-4xl">Forecast pipeline</h2>
      <p className="mt-2 max-w-prose text-sm/6 text-chalk/75">From completed pickups to a 12-hour forecast on the same fixed geography.</p>
      <ol className="mt-6 grid" aria-label="Forecast pipeline stages">
        {stages.map(({ title, detail, Icon }, i) => (
          <li key={title}>
            <motion.div initial={reducedMotion ? false : { opacity: 0, x: -12 }}
              whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true }}
              transition={{ duration: 0.35, delay: i * 0.035 }}
              className="flex items-start gap-3 border border-white/12 bg-graphite p-4 sm:gap-4 sm:px-5">
              <span aria-hidden="true" className="flex size-8 shrink-0 items-center justify-center border border-white/12 text-signal-lt"><Icon size={16} /></span>
              <div className="min-w-0">
                <h3 className="display text-2xl leading-tight">{title}</h3>
                <p className="mt-1 max-w-prose text-sm/6 text-chalk/75">{detail}</p>
                {i === 3 && <p className="mt-2 flex items-start gap-2 text-sm/6 text-volt">
                  <CloudRain size={16} className="mt-1 shrink-0" aria-hidden="true" />
                  {weather ? "Experimental variant adds six lagged ERA5 inputs at feature generation." : "Frozen v4 uses demand and time features. ERA5 weather is available as context."}
                </p>}
              </div>
            </motion.div>
            {i < stages.length - 1 && <ArrowDown aria-hidden="true" size={16} className="my-2 ml-6 text-signal-lt sm:ml-7" />}
          </li>
        ))}
      </ol>

      <div className="mt-7 border-t border-white/12 pt-6">
        <h3 className="display text-2xl leading-tight">Forecast serving and replay</h3>
        <p className="mt-2 text-sm/6 text-chalk/75">FastAPI serves single-region and all-region trajectories through the ordinary prediction routes.</p>
        <div className="mt-4 grid gap-px border border-white/12 bg-white/12 lg:grid-cols-2">
          <div className="bg-graphite p-4 sm:p-5">
            <h4 className="text-base font-medium text-volt">Default historical mode</h4>
            <p className="mt-2 text-sm/6 text-chalk/75">Forecast Studio uses the packaged observation panel and frozen v4. The experimental weather variant is available by explicit selection.</p>
          </div>
          <div className="bg-graphite p-4 sm:p-5">
            <h4 className="text-base font-medium text-volt">Local registry-backed replay</h4>
            <p className="mt-2 text-sm/6 text-chalk/75">Use prior bins sealed by issuance and resolve the active registry artifact. Apply candidate corrections after recursion and store the issued path and checksum in SQLite.</p>
          </div>
        </div>
        <p className="mt-4 text-sm/6 text-chalk/75">The ledger scores an issued forecast once its outcome bins become available. Promotion and rollback change the model for new forecast IDs. The Vercel preview displays a read-only recording of that workflow.</p>
      </div>
    </section>
  );
}

export default function ModelIntel() {
  const { modelVariant } = useApp();
  const weatherMode = modelVariant === "weather";
  const info = (weatherMode ? modelInfo.variants?.weather : undefined) ?? modelInfo;
  const metrics = ((weatherMode ? modelMetrics.variants?.weather : undefined) ?? modelMetrics.selected).primary;
  const specification = [
    ["Algorithm", "XGBoost + calendar feedback"],
    ["Geography", "30 fixed regions · offline MiniBatch K-means"],
    ["Features", `${info.feature_count} fitted`],
    ["Step size", "15 minutes"],
    ["Backend", "FastAPI · /predict and /predict/batch"],
    ["Weather", weatherMode ? "6 lagged ERA5 inputs" : "Context only / not a v4 input"],
  ];

  return (
    <div className="pb-20">
      <PageHead idx="05" kicker="Model Intelligence"
        title={<>INSIDE <span className="accent">THE ENGINE.</span></>}
        sub="Historical forecast evidence, the model pipeline, and registry-backed replay." />
      <ModelOperations />
      <div className="grid grid-cols-1 gap-px bg-white/10 xl:grid-cols-[minmax(0,1fr)_320px]">
        <ForecastPipeline featureCount={info.feature_count} weather={weatherMode} />
        <aside className="bg-graphite px-4 py-7 sm:px-6" aria-labelledby="model-spec-title">
          <h2 id="model-spec-title" className="display text-2xl leading-tight">Model specification</h2>
          <dl className="mt-3">
            {specification.map(([label, value]) => (
              <div key={label} className="grid grid-cols-[0.85fr_1.3fr] gap-3 border-b border-white/10 py-3 text-sm/5">
                <dt className="text-chalk/75">{label}</dt>
                <dd className="text-right text-chalk">{value}</dd>
              </div>
            ))}
          </dl>
          {weatherMode ? (
            <section className="mt-6 border-l-2 border-volt/50 pl-3">
              <h3 className="display text-xl leading-tight">Weather diagnostic</h3>
              <p className="mt-2 text-sm/6 text-chalk/75">June 2016 was reused for this experimental variant.</p>
              <p className="mt-2 text-sm"><span className="mono-num font-medium">{metrics.WAPE.toFixed(2)}</span>% cumulative 12-hour WAPE</p>
            </section>
          ) : (
            <section className="mt-6">
              <h3 className="display text-xl leading-tight">June benchmark detail</h3>
              <p className="mt-2 text-sm/6 text-chalk/75"><span className="mono-num font-medium text-chalk">{metrics.MAE.toFixed(2)}</span> trips mean absolute error per region and step across 12 hours.</p>
            </section>
          )}
          <p className="mt-6 border-t border-white/12 pt-4 text-sm/6 text-chalk/75">Benchmark and release intervals describe measured error. Individual forecasts are point estimates.</p>
        </aside>
      </div>
      {/* ---------------- ATTRIBUTION ---------------- */}
      <div className="mt-px grid grid-cols-1 gap-px bg-white/10 md:grid-cols-2">
        <div className="flex items-center gap-5 bg-obsidian p-6 sm:p-8">
          <UrbanFlowMark size={54} />
          <div>
            <div className="stencil">PROJECT AUTHOR</div>
            <div className="display mt-2 text-[28px] leading-none text-chalk sm:text-[34px]">
              SOHAM MAHESH GAONKHADKAR
            </div>
            <div className="mt-2.5 text-[13px] text-steel">
              Indian Institute of Technology Kharagpur
            </div>
          </div>
        </div>
        <div className="bg-obsidian p-6 sm:p-8">
          <Ch index="001" label="SYSTEM SUMMARY" />
          <div className="mt-4 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3">
            {[
              ["2016", "OBSERVATION YEAR"],
              ["30", "DEMAND REGIONS"],
              [String(info.feature_count), "FEATURES"],
              ["15", "MINUTE STEPS"],
              [`${metrics.WAPE.toFixed(2)}%`, weatherMode?"DIAGNOSTIC WAPE":"TEST WAPE"],
              [metrics.R2.toFixed(4), weatherMode?"DIAGNOSTIC R²":"TEST R²"],
            ].map(([v, l]) => (
              <div key={l} className="rule-t pt-2.5">
                <div className="mono-num text-[19px] text-signal">{v}</div>
                <div className="stencil mt-1.5" style={{ fontSize: 8 }}>
                  {l}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
