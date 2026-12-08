import { useId } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { CloudRain, Database, GitBranch, Layers, Monitor, RotateCcw, Server, ShieldCheck, Sparkles } from "lucide-react";

import ModelOperations from "@/components/ModelOperations";
import ModernModelIntelligence from "@/components/ModernModelIntelligence";
import { Ch, useApp } from "@/components/ui";
import { modelInfo, modelMetrics, REGIONS } from "@/lib/data";
import { PageHead } from "@/pages/ForecastStudio";
import "./model-intelligence.css";

const research = "https://github.com/Sohamgaonkhadkar/UBER-DEMAND-PREDICTION/blob/main/docs/LOCAL_LIFECYCLE_RESULTS.md";

function FlowConnector({ blue = false }: { blue?: boolean }) {
  return <span aria-hidden="true" className={`intel-connector ${blue ? "intel-connector-blue" : ""}`} />;
}

function RecursiveDiagram({ compact }: { compact: boolean }) {
  const arrow = useId();
  const title = useId();
  const description = useId();
  const width = compact ? 300 : 680;
  const height = compact ? 282 : 175;
  const box = compact ? 172 : 174;
  const x = compact ? 30 : 16;
  const y = compact ? 14 : 24;
  const positions = compact ? [[x, y], [x, y + 84], [x, y + 168]] : [[x, y], [x + 236, y], [x + 472, y]];
  const labels = [
    ["OBSERVED LAGS", "16-day context", "input"],
    ["XGBOOST + CALENDAR", "Predict all 30 regions", "model"],
    ["RECURSIVE STATE", "Append blended trips", "output"],
  ];
  const forward = compact ? ["M116 70V96", "M116 154V180"] : ["M190 52H248", "M426 52H484"];
  const feedback = compact ? "M202 210H263V42H205" : "M575 81V125H103V83";

  return (
    <svg className={`w-full ${compact ? "sm:hidden" : "hidden sm:block"}`}
      viewBox={`0 0 ${width} ${height}`} role="img" aria-labelledby={title} aria-describedby={description}>
      <title id={title}>Recursive forecasting feedback loop</title>
      <desc id={description}>Start with 16 days of observations. At each 15-minute step, predict all 30 regions, blend with the calendar profile, and append the resulting counts before generating features for the next step. Repeat for up to 48 steps.</desc>
      <defs>
        <marker id={arrow} markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto">
          <path d="M0 0 L7 3.5 L0 7 Z" fill="var(--color-signal)" />
        </marker>
      </defs>
      {forward.map(d => <path key={d} d={d} className="intel-forward" markerEnd={`url(#${arrow})`} />)}
      <path d={feedback} className="intel-feedback" markerEnd={`url(#${arrow})`} />
      {labels.map(([k, v, type], i) => (
        <g key={k} className={`intel-flow-box intel-flow-${type}`} transform={`translate(${positions[i].join(" ")})`}>
          <rect width={box} height="56" />
          <text x="11" y="21" className="intel-svg-kicker">{k}</text>
          <text x="11" y="42" className="intel-svg-label">{v}</text>
        </g>
      ))}
      {compact ? (
        <text x="245" y="109" className="intel-svg-feedback" fill="var(--color-signal-lt)" textAnchor="middle">
          <tspan x="245" dy="0">FEED</tspan><tspan x="245" dy="15">BACK</tspan><tspan x="245" dy="27">15 MIN</tspan>
        </text>
      ) : <text x="339" y="151" className="intel-svg-feedback" textAnchor="middle">FEED BACK INTO LAGS · ADVANCE 15 MINUTES</text>}
    </svg>
  );
}

function ForecastPipeline({ featureCount, weather }: { featureCount: number; weather: boolean }) {
  const reduce = useReducedMotion();
  const stages = [
    { title: "Retained Yellow Taxi trips", detail: "Filter completed trips by pickup and drop-off coordinates, fare and distance.", Icon: Database },
    { title: "Frozen spatial assignment", detail: "Scale pickup coordinates and assign each trip to the nearest of 30 fixed K-means centers.", Icon: GitBranch },
    { title: "15-minute regional counts", detail: "Count retained pickups by region and quarter hour.", Icon: Layers },
    { title: "Availability validation", detail: "Read the preceding 1,536 bins. Local replay requires every input bin to be sealed by issuance.", Icon: ShieldCheck },
    { title: `${featureCount} Fitted Features`, detail: "Build ordered lags, rolling statistics, cyclic time and calendar inputs.", Icon: Sparkles },
    { title: "XGBoost + calendar", detail: "Blend the joint prediction with the training-only calendar profile.", Icon: Sparkles },
    { title: "Joint recursive inference", detail: "Feed back blended counts for all 30 regions at each step, up to 48 steps.", Icon: RotateCcw },
    { title: "FastAPI", detail: "Serve single-region and joint forecasts through /predict and /predict/batch.", Icon: Server },
    { title: "UrbanFlow frontend", detail: "Forecast Studio, City Explorer and Model Intelligence use the same historical evidence.", Icon: Monitor },
  ];

  return (
    <section id="forecast-pipeline" aria-labelledby="pipeline-title" className="scroll-mt-36 bg-obsidian px-4 py-7 sm:px-8">
      <Ch index="SEQ" label="Data pipeline / forward path" tone="signal" />
      <h2 id="pipeline-title" className="display mt-3 text-3xl leading-tight sm:text-4xl">Forecast pipeline</h2>
      <ol className="mx-auto mt-6 max-w-2xl" aria-label="Forecast pipeline stages">
        {stages.map(({ title, detail, Icon }, i) => (
          <li key={title}>
            {i === 4 && (
              <div className={`intel-weather ml-6 border border-volt/30 bg-volt/7 px-3 py-2.5 sm:ml-auto sm:w-[46%] ${weather ? "intel-weather-linked" : ""}`}>
                <span aria-hidden="true" className="intel-weather-wire" />
                <div className="flex items-start gap-2.5">
                  <CloudRain size={17} className="mt-0.5 shrink-0 text-volt" aria-hidden="true" />
                  <div>
                    <p className="text-sm font-semibold text-volt">{weather ? "Experimental ERA5 input" : "Historical ERA5 context"}</p>
                    <p className="mt-1 text-xs/5 text-chalk/80">{weather ? "Six lagged weather features enter step 05." : "Context only. Frozen v4 uses demand and time features."}</p>
                  </div>
                </div>
              </div>
            )}
            {i > 0 && <FlowConnector blue={i === 4 && weather} />}
            <motion.div
              initial={reduce ? false : { opacity: 0, x: -14 }}
              whileInView={{ opacity: 1, x: 0 }}
              viewport={{ once: true }}
              transition={{ duration: reduce ? 0 : 0.38, delay: reduce ? 0 : (i % 3) * 0.045 }}
              className="group grid grid-cols-[1.35rem_2rem_minmax(0,1fr)] items-start gap-2.5 border border-white/12 bg-graphite p-3.5 transition-colors hover:border-signal/60 sm:gap-4 sm:px-5">
              <span className="mono-num pt-2 text-xs text-signal-lt" aria-hidden="true">{String(i + 1).padStart(2, "0")}</span>
              <span aria-hidden="true" className="flex size-8 items-center justify-center border border-white/14 text-steel group-hover:border-signal/70 group-hover:text-signal-lt"><Icon size={15} strokeWidth={1.65} /></span>
              <div>
                <h3 className="display text-xl leading-tight text-chalk sm:text-[1.4rem]">{title}</h3>
                <p className="mt-0.5 text-sm/5 text-chalk/75">{detail}</p>
              </div>
            </motion.div>
          </li>
        ))}
      </ol>

      <figure className="mt-9" aria-labelledby="recursive-title">
        <Ch index="REC" label="Sequential inference" tone="signal" />
        <h3 id="recursive-title" className="display mt-3 text-2xl leading-tight">Recursive multi-step forecasting</h3>
        <div className="mt-4 border border-white/12 bg-graphite p-3 sm:p-5">
          <RecursiveDiagram compact />
          <RecursiveDiagram compact={false} />
          <figcaption className="border-t border-white/12 px-1 pt-3 text-sm/6 text-chalk/75">
            Repeat each quarter hour from 15 minutes to 12 hours. Local replay applies any registered candidate correction after this recursion.
          </figcaption>
        </div>
      </figure>
      <div className="mt-6 grid gap-px border border-white/12 bg-white/12 md:grid-cols-2">
        <div className="bg-graphite p-4">
          <h3 className="text-sm font-medium text-volt">Default historical mode</h3>
          <p className="mt-1.5 text-sm/6 text-chalk/75">Forecast Studio reads the packaged observation panel and uses frozen v4 by default.</p>
        </div>
        <div className="bg-graphite p-4">
          <h3 className="text-sm font-medium text-volt">Local registry-backed replay</h3>
          <p className="mt-1.5 text-sm/6 text-chalk/75">Resolve the active registry artifact at issuance and persist the forecast ID, path and checksum in SQLite.</p>
        </div>
      </div>
    </section>
  );
}

function BenchmarkRail({ featureCount, weather }: { featureCount: number; weather: boolean }) {
  const reduce = useReducedMotion();
  const { selected, origins, points, variants } = modelMetrics;
  const score = selected.primary;
  const metrics = [
    { label: "WAPE", value: score.WAPE.toFixed(4), unit: "%", detail: "Cumulative across 12 hours" },
    { label: "MAE", value: score.MAE.toFixed(4), unit: "", detail: "Trips per region and step" },
    { label: "RMSE", value: score.RMSE.toFixed(4), unit: "", detail: "Trips per region and step" },
    { label: "R²", value: score.R2.toFixed(6), unit: "", detail: "Across all 12-hour forecasts" },
  ];
  const weatherScore = variants?.weather?.primary;

  return (
    <aside className="bg-graphite px-4 py-7 sm:px-6" aria-labelledby="benchmark-rail">
      <Ch index="EVAL" label="Frozen model benchmark" tone="signal" />
      <h2 id="benchmark-rail" className="display mt-3 text-3xl leading-tight">June 2016 · Frozen v4</h2>
      <p className="mt-2 text-sm/6 text-chalk/75">
        {points.toLocaleString()} evaluated predictions · {origins} forecast origins · {REGIONS.length} regions
      </p>
      <dl className="mt-5 grid grid-cols-2 gap-px border border-white/10 bg-white/10 xl:grid-cols-1 xl:border-x-0">
        {metrics.map(metric => (
          <div key={metric.label} className="bg-graphite px-3 py-4 sm:px-4 xl:px-0">
            <dt className="stencil stencil-signal">{metric.label}</dt>
            <dd className="mono-num mt-2 flex flex-wrap items-baseline gap-x-1 text-[clamp(1.25rem,6vw,2.7rem)] font-bold leading-none text-chalk">
              <motion.span initial={reduce ? false : { opacity: 0, y: 10 }} whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }} transition={{ duration: reduce ? 0 : 0.4 }}>{metric.value}</motion.span>
              {metric.unit && <span className="text-base text-acid">{metric.unit}</span>}
            </dd>
            <p className="mt-2 text-xs/5 text-chalk/75">{metric.detail}</p>
          </div>
        ))}
      </dl>
      <dl className="mt-5 divide-y divide-white/10 border-y border-white/10">
        {[
          ["15-minute WAPE", `${selected.cumulative["1"].WAPE.toFixed(4)}%`],
          ["Individual lead-48 WAPE", `${selected.at_lead["48"].WAPE.toFixed(4)}%`],
          ["12-hour bias", `${score.bias_pct >= 0 ? "+" : ""}${score.bias_pct.toFixed(4)}%`],
        ].map(([label, value]) => (
          <div key={label} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-2.5 text-sm">
            <dt className="text-chalk/75">{label}</dt><dd className="mono-num text-chalk">{value}</dd>
          </div>
        ))}
      </dl>
      <div className="mt-7 border-l-2 border-volt/50 pl-4">
        <h3 className="display text-xl leading-tight">Weather diagnostic</h3>
        <p className="mt-2 text-sm/6 text-chalk/75">
          {weatherScore ? <><span className="mono-num text-volt">{weatherScore.WAPE.toFixed(2)}</span>% cumulative WAPE on the reused June window. </> : null}
          {weather ? `The selected experimental model uses ${featureCount} features, including six lagged ERA5 inputs.` : "Context only. The experimental variant can be selected in the model menu."}
        </p>
      </div>
      <div className="mt-6 border-t border-white/12 pt-5">
        <h3 className="display text-xl leading-tight">Challenger evidence</h3>
        <p className="mt-2 text-sm/6 text-chalk/75">The direct residual head improved April–May development WAPE by 0.0019 percentage points. The paired 95% interval ran from −0.0447 to +0.0503 points. Frozen v4 remains champion.</p>
        <p className="mt-2 text-sm/6 text-chalk/75">The replay-trained calibration reports fit-only error. The synthetic release demo exercises registry behavior.</p>
        <a className="mt-3 inline-block text-sm text-volt underline-offset-4 hover:underline" href={research}>Read the research evidence</a>
      </div>
    </aside>
  );
}

export default function ModelIntel() {
  const { modelVariant } = useApp();
  const weather = modelVariant === "weather";
  const info = (weather ? modelInfo.variants?.weather : undefined) ?? modelInfo;

  return (
    <div className="pb-14">
      <PageHead idx="05" kicker="Model Intelligence" title={<>INSIDE <span className="accent">THE ENGINE.</span></>}
        sub={__MODERN_EXPERIMENT__ ? "Historical v4 evidence, modern TLC forecasting and the lifecycle of both model families." : "Historical forecast evidence, the recursive model and the release workflow."} />
      <div className="flex flex-wrap gap-x-5 gap-y-2 border-b border-white/10 px-4 pb-4 text-sm sm:px-8">
        <button type="button" onClick={() => document.getElementById("forecast-pipeline")?.scrollIntoView()} className="text-volt underline-offset-4 hover:underline">Forecast pipeline</button>
        <button type="button" onClick={() => document.getElementById("model-operations")?.scrollIntoView()} className="text-signal-lt underline-offset-4 hover:underline">Model Operations</button>
        {__MODERN_EXPERIMENT__ && <button type="button" onClick={() => document.getElementById("modern-intelligence")?.scrollIntoView()} className="text-volt underline-offset-4 hover:underline">Modern TLC experiment</button>}
      </div>
      <div className="grid grid-cols-1 gap-px bg-white/10 xl:grid-cols-[minmax(0,1fr)_340px]">
        <ForecastPipeline featureCount={info.feature_count} weather={weather} />
        <BenchmarkRail featureCount={info.feature_count} weather={weather} />
      </div>
      <ModelOperations />
      {__MODERN_EXPERIMENT__ && <ModernModelIntelligence />}
    </div>
  );
}
