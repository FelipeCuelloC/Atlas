// Tipos de la API /api/tes/*. Derivados de docs/contracts/tes_artifacts.md y del snapshot sellado de pruebas.
export type TesExactness = "published" | "exact" | "model";
export type TesGroup = "curva" | "forwards" | "inflacion" | "real";
export type TesCurveKey = "cop" | "uvr";

export interface TesSummary {
  as_of: string | null;
  data_date: string | null;
  business_days_behind: number | null;
  stale: boolean;
  build_id: string | null;
  conventions_verified: boolean;
  publication: { reviewed: boolean; reviewed_on?: string | null; note?: string };
  latest_monitor: { instance_id: string; as_of: string } | null;
  inbox_pending: number;
}

export interface TesMetric {
  id: string;
  label: string;
  group: TesGroup;
  value: number | null;
  unit: "pct" | "bp" | string;
  exactness: TesExactness;
  pctile_1y: number | null;
  pctile_5y: number | null;
  pctile_all: number | null;
  z_1y: number | null;
  n_all: number | null;
  change_1w: number | null;
  change_1m: number | null;
  change_1y: number | null;
}

export type TesNodes = Record<string, number | null>;

export interface TesInput {
  series: string;
  source_id: string;
  source_url: string;
  last_observed_on: string | null;
  rows: number;
  raw_sha256: string;
}

export interface TesCurveHistoryPoint {
  date: string;
  cop?: TesNodes;
  uvr?: TesNodes;
}

export interface TesCurve {
  tenors: number[];
  tau: number;
  cop_ns: (number | null)[];
  cop_linear: (number | null)[];
  uvr_ns?: (number | null)[];
  uvr_linear?: (number | null)[];
  history?: Partial<Record<"1w" | "1m" | "1y", TesCurveHistoryPoint>>;
  tau_sensitivity_bp?: Record<string, number | null>;
}

export interface TesCarryRoll {
  carry_bp: number | null;
  roll_bp: number | null;
  total_bp: number | null;
  flag?: string;
}

export interface TesParBond {
  tenor: number;
  curve: TesCurveKey;
  par_yield: number | null;
  macaulay: number | null;
  modified: number | null;
  convexity: number | null;
  dv01: number | null;
  dv01_bump?: number | null;
  exactness: TesExactness;
  carry_roll?: Partial<Record<"3m" | "12m", TesCarryRoll>>;
  carry_roll_unit?: string;
}

export interface TesScenario {
  id: string;
  label: string;
  shocks_bp: Record<string, number>;
  curve?: TesCurveKey;
  price_change_pct: Record<string, number | null>;
}

export interface TesPca {
  window: string;
  n: number;
  labels: string[];
  explained: number[];
  loadings: number[][];
  unit?: string;
  note?: string;
}

export interface TesEvent {
  date: string;
  kind: string;
  label: string;
  status?: string;
  source_id?: string;
}

export interface TesEventWindow {
  window_days: number;
  series: string;
  direction?: "hike" | "cut" | "all" | string;
  mean_bp: number | null;
  t_stat: number | null;
  n: number;
}

export interface TesEvents {
  upcoming: TesEvent[];
  banrep_changes?: {
    n: number;
    n_hikes?: number;
    n_cuts?: number;
    first_change?: string;
    last_change?: string;
    windows: TesEventWindow[];
    note?: string;
  };
}

export interface TesSnapshot {
  schema: string;
  as_of: string;
  build_id: string;
  vintage: string;
  conventions: { zero_compounding: string; day_count: string; verified: boolean };
  inputs: TesInput[];
  nodes: { cop: TesNodes; uvr?: TesNodes };
  policy_rate: { value: number | null; date: string | null };
  ipc: { index: number | null; date: string | null; annual_pct: number | null; monthly_pct: number | null };
  metrics: TesMetric[];
  curve: TesCurve;
  par_bonds: TesParBond[];
  scenarios: TesScenario[];
  pca?: TesPca | null;
  events: TesEvents;
  flags: string[];
  attribution: string[];
  disclaimer: string;
  recommendation: null;
  investment_ready: false;
  live_trading: false;
}

export interface TesSeriesResponse {
  dates: string[];
  series: Record<string, (number | null)[]>;
}

export interface TesBondParams {
  coupon: number;
  maturity_years: number;
  frequency: 1 | 2;
  yield?: number;
  price?: number;
}

export interface TesBondResponse {
  inputs: Record<string, number | string | null>;
  price: { dirty: number | null; clean: number | null; accrued: number | null };
  yield: number | null;
  risk: { macaulay: number | null; modified: number | null; convexity: number | null; dv01: number | null; dv01_bump?: number | null };
  from_curve: { price: number | { dirty?: number | null; clean?: number | null; accrued?: number | null } | null; yield: number | null } | null;
  scenarios: { id: string; label: string; price_change_pct: number | null }[];
  conventions_verified: boolean;
  exactness: TesExactness;
}

export interface TesInstanceRef {
  instance_id: string;
  as_of: string;
  built_at: string;
  sha256: string;
  superseded_by: string | null;
}

export interface TesCatalogProduct {
  product_id?: string;
  id?: string;
  title?: string;
  question?: string;
  cadence?: string;
  exactness?: string;
  instances: TesInstanceRef[];
}

export interface TesCatalogResponse {
  products: TesCatalogProduct[];
}

export interface TesEnvelope {
  schema: string;
  product_id: string;
  instance_id: string;
  as_of: string;
  built_at: string;
  code_version: string;
  analytics_build_id: string;
  vintage: string;
  inputs: Partial<TesInput>[];
  conventions: Record<string, unknown>;
  exactness: Record<string, unknown> | string;
  data: unknown;
  flags: string[];
  attribution: string[];
  disclaimer: string;
  supersedes: string | null;
  sha256: string;
}

export interface TesForecast {
  forecast_id?: string;
  id?: string;
  question?: string;
  outcomes?: string[];
  probabilities?: number[];
  resolves_on?: string;
  rule?: string;
  status?: string;
  created_at?: string;
  outcome?: string | null;
  brier?: number | null;
  score?: number | null;
}

export interface TesForecastsResponse {
  forecasts: TesForecast[];
  scoring?: Record<string, unknown>;
}
