import { useEffect, useState } from "react";
import { AlertTriangle, Loader2, Play } from "lucide-react";
import ForecastChart from "@/components/ForecastChart";
import { Ch, Field, inputCls, SignalButton } from "@/components/ui";
import { API_URL, HORIZONS, nyShort, toLocalInputValue, type ForecastPoint } from "@/lib/data";
import { PageHead } from "@/pages/ForecastStudio";

type Level = "city" | "borough" | "region" | "zone";
type Place = { id: number; name: string; borough: string };
type Lead = "same_day" | "1d" | "1w" | "1m" | "3m" | "6m";
type Provenance = {
  issued_at: string;
  model_version: string;
  latest_eligible_tlc_month: string;
  independent_release_gate: "pending";
  uncertainty: { intervals_available: false; reason: string };
};
type Catalog = Provenance & {
  earliest_start: string;
  latest_start_date: string;
  boroughs: string[];
  regions: Place[];
  zones: Place[];
};
type Forecast = Provenance & {
  forecast: ForecastPoint[];
  forecast_start: string;
  forecast_start_distance: Lead;
  seconds_to_start: number;
  location: { name: string };
};

const LEADS: Record<Lead, string> = {
  same_day: "Same day",
  "1d": "Up to 1 day",
  "1w": "Up to 1 week",
  "1m": "Up to 1 month",
  "3m": "Up to 3 months",
  "6m": "Up to 6 months",
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL.replace(/\/$/, "")}/modern/${path}`, init);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "The experimental forecast service is unavailable.");
  }
  return response.json();
}

function displayDistance(seconds: number) {
  return seconds < 48 * 3600
    ? `${(seconds / 3600).toFixed(1)} hours from issue`
    : `${(seconds / 86400).toFixed(1)} days from issue`;
}

function displayIssue(value: string) {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", year: "numeric", month: "short", day: "numeric",
    hour: "numeric", minute: "2-digit", second: "2-digit", timeZoneName: "short",
  }).format(new Date(value));
}

export default function ModernForecast() {
  const [catalog, setCatalog] = useState<Catalog>();
  const [origin, setOrigin] = useState({ date: "", time: "" });
  const [horizon, setHorizon] = useState(48);
  const [level, setLevel] = useState<Level>("city");
  const [location, setLocation] = useState("");
  const [result, setResult] = useState<Forecast>();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const abort = new AbortController();
    request<Catalog>("catalog", { signal: abort.signal }).then((next) => {
      if (!abort.signal.aborted) {
        setCatalog(next);
        setOrigin(toLocalInputValue(new Date(next.earliest_start)));
      }
    }).catch((failure: unknown) => {
      if (!abort.signal.aborted) setError(failure instanceof Error ? failure.message : "The catalog is unavailable.");
    });
    return () => abort.abort();
  }, [attempt]);

  const options = !catalog || level === "city" ? [] : level === "borough"
    ? catalog.boroughs.map((name) => ({ id: name, name }))
    : catalog[level === "region" ? "regions" : "zones"].map(({ id, name }) => ({ id: String(id), name: `${id} · ${name}` }));

  const generate = async (event: React.FormEvent) => {
    event.preventDefault();
    setPending(true);
    setResult(undefined);
    setError("");
    try {
      const next = await request<Forecast>("predict", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          datetime: `${origin.date}T${origin.time}`,
          horizon,
          level,
          location_id: level === "city" ? null : level === "borough" ? location || options[0]?.id : Number(location || options[0]?.id),
        }),
      });
      if (next.forecast.length !== horizon || next.forecast.some(({ prediction }) => !Number.isFinite(prediction) || prediction < 0)) {
        throw new Error("The experimental forecast returned an invalid response.");
      }
      setResult(next);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The experimental forecast is unavailable.");
    } finally {
      setPending(false);
    }
  };

  const provenance = result ?? catalog;
  return (
    <div className="pb-20">
      <PageHead idx="02" kicker="Forecast Studio · Modern experiment"
        title={<>FORECAST <span className="accent">MODERN DEMAND.</span></>}
        sub="NYC Yellow Taxi pickup projections at 15-minute resolution. Select a start from today through six calendar months ahead." />
      <div className="grid grid-cols-1 gap-px bg-white/10 xl:grid-cols-[300px_minmax(0,1fr)]">
        <form onSubmit={generate} className="space-y-4 bg-graphite p-5">
          <Ch index="CTRL" label="MODERN FORECAST PARAMETERS" tone="signal" />
          {catalog && <>
            <Field index="1" label="Geographic level">
              <select className={inputCls} value={level} onChange={(event) => { setLevel(event.target.value as Level); setLocation(""); }}>
                <option value="city">New York City</option><option value="borough">Borough</option>
                <option value="region">30-region geography</option><option value="zone">262 taxi zones</option>
              </select>
            </Field>
            {options.length > 0 && <Field index="2" label="Location">
              <select className={inputCls} value={location || options[0].id} onChange={(event) => setLocation(event.target.value)}>
                {options.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
              </select>
            </Field>}
            <Field index="3" label="Forecast date · New York">
              <input required type="date" className={inputCls} value={origin.date}
                min={catalog.earliest_start.slice(0, 10)} max={catalog.latest_start_date}
                onChange={(event) => setOrigin({ ...origin, date: event.target.value })} />
            </Field>
            <Field index="4" label="Start time · New York">
              <input required type="time" step={900} className={inputCls} value={origin.time}
                onChange={(event) => setOrigin({ ...origin, time: event.target.value })} />
            </Field>
            <Field index="5" label="Forecast duration">
              <select className={inputCls} value={horizon} onChange={(event) => setHorizon(Number(event.target.value))}>
                {HORIZONS.map(({ steps, label }) => <option key={steps} value={steps}>{label}</option>)}
              </select>
            </Field>
            <SignalButton type="submit" className="w-full px-3" disabled={pending} arrow={false}>
              {pending ? <Loader2 className="animate-spin" size={16} /> : <Play size={16} />} Generate modern forecast
            </SignalButton>
          </>}
          {!catalog && !error && <p className="text-sm text-steel" role="status">Loading the experimental registry…</p>}
          {!catalog && error && <SignalButton onClick={() => { setError(""); setAttempt(attempt + 1); }}>Retry connection</SignalButton>}
        </form>
        <section className="min-w-0 bg-obsidian p-4 sm:p-6" aria-label="Modern forecast results">
          <Ch index="TLC" label="EXPERIMENTAL POINT FORECAST" tone="signal" />
          {provenance && (
            <dl className="mt-5 grid grid-cols-2 gap-3 border-b border-white/10 pb-4 text-sm lg:grid-cols-4">
              <div><dt className="text-steel">Latest eligible TLC month</dt><dd className="mono-num mt-1">{provenance.latest_eligible_tlc_month}</dd></div>
              <div><dt className="text-steel">Forecast issued</dt><dd className="mono-num mt-1">{result ? displayIssue(result.issued_at) : "Awaiting forecast"}</dd></div>
              <div><dt className="text-steel">Forecast-start distance</dt><dd className="mono-num mt-1">{result ? LEADS[result.forecast_start_distance] : "Awaiting forecast"}</dd>
                {result && <dd className="mt-1 text-xs text-steel">{displayDistance(result.seconds_to_start)}</dd>}
              </div>
              <div><dt className="text-steel">Model version</dt><dd className="mono-num mt-1 break-words">{provenance.model_version}</dd></div>
            </dl>
          )}
          <p className="mt-4 max-w-[64ch] text-sm leading-relaxed text-chalk/80">
            Independent review pending. {provenance?.uncertainty.reason ?? "Prediction intervals are unavailable during the experiment."}
          </p>
          {error && <p role="alert" className="mt-4 flex gap-2 text-sm text-signal"><AlertTriangle size={16} />{error}</p>}
          {pending && <p role="status" className="mt-6 text-sm text-steel">Generating forecast…</p>}
          {result && (
            <>
              <h2 className="mt-6 text-xl text-chalk">{result.location.name}</h2>
              <ForecastChart forecastOnly history={[]} forecast={result.forecast} signature={`${result.issued_at}-${result.forecast_start}`} height={270} />
              <div className="mt-5 overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-white/15 text-steel"><tr><th className="py-2">Valid time · New York</th><th className="py-2 text-right">Expected pickups</th></tr></thead>
                  <tbody>{result.forecast.map(({ datetime, prediction }) => (
                    <tr key={datetime} className="border-b border-white/10 hover:bg-white/5">
                      <td className="mono-num py-2">{nyShort(new Date(datetime))}</td>
                      <td className="mono-num py-2 text-right">{prediction.toFixed(2)}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
