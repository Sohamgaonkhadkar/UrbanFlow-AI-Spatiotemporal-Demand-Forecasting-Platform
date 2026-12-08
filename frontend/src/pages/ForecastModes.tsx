import ForecastStudio from "@/pages/ForecastStudio";
import ModernForecast from "@/pages/ModernForecast";

const experiment = __MODERN_EXPERIMENT__;

export default function ForecastModes({ modern, setModern }: { modern: boolean; setModern: (value: boolean) => void }) {
  if (!experiment) return <ForecastStudio />;

  return (
    <>
      <nav aria-label="Forecast mode" className="flex flex-wrap gap-2 border-b border-white/10 px-5 py-3 sm:px-8">
        {["Historical v4", "Modern experiment"].map((label, index) => {
          const active = modern === Boolean(index);
          return (
            <button key={label} type="button" aria-pressed={active} onClick={() => setModern(Boolean(index))}
              className={`border px-3 py-2 text-[12.5px] transition-colors hover:border-signal ${active ? "border-signal bg-signal/10 text-signal" : "border-white/15 text-chalk/85"}`}>
              {label}
            </button>
          );
        })}
      </nav>
      <div hidden={modern}><ForecastStudio /></div>
      {modern && <ModernForecast />}
    </>
  );
}
