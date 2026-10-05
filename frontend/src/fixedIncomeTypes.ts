export interface FixedIncomeSource {
  source_id: string;
  label: string;
  origin: string;
  url: string;
  terms_url: string;
  status: "available" | "restricted" | "not_found";
  last_data_date: string | null;
  last_consulted_at: string | null;
  last_attempt_status: string;
  last_error: string | null;
}

export interface FixedIncomeSeries {
  series: string;
  source_id: string;
  unit: string;
  count: number;
  first_date: string | null;
  last_date: string | null;
  last_value: number | null;
  age_days: number | null;
  freshness: string;
  continuity: {status: string; missing_count: number; missing: string[]};
  last_provenance: {source_url: string; raw_sha256: string; first_seen: string} | null;
}

export interface FixedIncomeStatus {
  status: "empty" | "partial";
  as_of: string;
  observations: number;
  batches: number;
  series: FixedIncomeSeries[];
  sources: FixedIncomeSource[];
  events: {event_id: string; title: string; event_date: string; event_time: string | null;
    timezone: string; source_url: string; event_url: string; status: string; first_seen: string}[];
  gaps: string[];
  disclaimer: string;
  recommendation: null;
  investment_ready: false;
  live_trading: false;
}
