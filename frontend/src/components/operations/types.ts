export interface Score {
  wape: number | null;
  observations: number;
  volume: number;
}

export interface RegionalScore {
  region: number;
  active: Score;
  candidate: Score;
}

export interface HorizonScore {
  steps: number;
  cumulative: { active: number | null; candidate: number | null };
  individual: { active: number | null; candidate: number | null };
}

export interface Evaluation {
  reasons: string[];
  compared_with?: string;
  replaced?: string;
  candidate_sha256?: string;
  evidence?: {
    kind: string;
    start: string;
    end_exclusive: string;
    complete_label_fraction: number;
    data_fingerprint: string;
  };
  metrics?: {
    regions: RegionalScore[];
    origins: number;
    active: Score;
    candidate: Score;
    paired_gain_95ci: [number, number];
    by_horizon?: HorizonScore[];
  };
}

export interface Decision {
  id: number;
  model_id: string;
  action: string;
  recorded_at: string;
  details: Evaluation;
}

export interface ReplayEvent {
  id: string;
  kind: "issued" | "delayed" | "scored" | "rejected" | "promoted" | "rollback";
  at: string | null;
  recorded_at?: string;
  title: string;
  model_id?: string;
  forecast_id?: string;
  steps?: number;
  available_at?: string | null;
  decision_id?: number;
  metrics?: Score;
}

export interface Benchmark {
  period: string;
  origins: number;
  points: number;
  model_id: string;
  wape_95ci: [number, number];
  provenance: { training_cutoff: string; geography_sha256: string; feature_schema_sha256: string; artifact_sha256: string };
  horizons: { steps: number; cumulative: number | null; individual: number | null }[];
}

export interface Operations {
  as_of: string | null;
  scope: "fixture" | "historical";
  source?: "recorded_demo";
  recorded_run?: {
    staged_bins?: number;
    delayed?: { forecast_blocked?: string };
    http_verification?: {calls: {
      forecast_id: string; status: number; model_id?: string; artifact_sha256?: string;
      predictions_sha256?: string; detail?: string;
    }[]};
  };
  timeline?: ReplayEvent[];
  benchmark?: Benchmark;
  freshness: { warning: boolean; recent_overdue_bins: number } | null;
  missingness: { missing: number; expected: number } | null;
  feature_shift: { relative_l1: number | null; warning: boolean } | null;
  observed_error: { label_fraction: number } | null;
  latest_completed_error: { metrics: Score } | null;
  retraining_signal?: { triggered: boolean; reason: string } | null;
  registry: {
    active: string;
    active_sha256: string;
    previous: string | null;
    candidates: { model_id: string; checksum: string; decision?: string; trained_through?: string; run_id?: string }[];
    last_decision: Decision | null;
    latest_evaluation: Decision | null;
    history?: Decision[];
  };
}

export function modelLabel(id: string) {
  if (id === "v4_calendar_feedback") return "Calendar feedback v4";
  if (id === "fixture_bad") return "Negative-control calibration";
  if (id === "fixture_calibrated") return "Regional calibration";
  if (id.startsWith("replay_calibration")) return "Replay-trained calibration";
  if (id.includes("direct")) return "Direct residual model";
  return "Registered candidate";
}

export function percent(value: number | null | undefined) {
  return value == null ? "—" : `${value.toFixed(2)}%`;
}

export function horizonLabel(steps: number) {
  return steps < 4 ? `${steps * 15} min` : `${steps / 4} hr`;
}
