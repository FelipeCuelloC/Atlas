export type JsonRecord = Record<string, unknown>;

export interface SystemStatus {
  status: string;
  research_only: boolean;
  investment_ready: boolean;
  live_trading: boolean;
}

export interface WatchlistSummary {
  dossiers_ready: number;
  research_ready: number;
  research_partial: number;
  open_alerts: number;
  generated_at?: string | null;
  tickers?: string[];
  companies?: number;
  live_trading?: boolean;
}

export interface QuantMetrics {
  cagr?: number;
  annualized_volatility?: number;
  sharpe_zero_risk_free?: number;
  max_drawdown?: number;
  total_return?: number;
  annualized_turnover?: number;
  total_cost_return_fraction?: number;
  observations?: number;
  start_date?: string;
  end_date?: string;
  status?: string;
}

export interface PortfolioPosition {
  symbol: string;
  target_weight: number;
  factor_score?: number;
  score_rank?: number;
}

export interface QuantSummary extends JsonRecord {
  run_id?: string;
  status?: string;
  strategy?: string;
  as_of?: string;
  data_start?: string;
  data_end?: string;
  research_ready?: boolean;
  investment_ready?: boolean;
  live_trading?: boolean;
  factor_metrics?: QuantMetrics;
  metrics?: QuantMetrics;
  folds?: number;
  transaction_cost_bps?: number;
  universe?: string[];
  known_limitations?: string[];
  tournament?: {
    comparison_policy?: string;
    strategy_count?: number;
    complete_strategies?: number;
    automatic_winner?: null;
    fundamental_coverage?: JsonRecord;
    common_evaluation_window?: JsonRecord;
  };
  monitoring?: {
    status?: string;
    baseline?: string;
    alerts?: number;
  };
  universe_contract?: {
    universe_id?: string;
    label?: string;
    membership_mode?: string;
    membership_records?: number;
    symbols?: number;
    survivorship_controlled?: boolean;
    delistings_included?: boolean;
    backfilled_current_snapshot?: boolean;
    contract_sha256?: string;
  };
  capacity?: {
    status?: string;
    policy?: string;
    aum_scenarios_usd?: number[];
    participation_limit?: number;
    strategy_scenarios?: number;
    fully_covered_scenarios?: number;
    automatic_aum?: null;
  };
  robustness?: {
    status?: string;
    cost_scenarios_bps?: number[];
    strategy_scenarios?: number;
    automatic_selection?: null;
  };
  evidence?: {
    status?: string;
    policy?: string;
    registration_status?: string;
    prospective?: boolean;
    prior_exposure_to_results?: boolean;
    oos_folds?: number;
    common_oos_observations?: number;
    complete_strategies?: number;
    confidence_level?: number;
    bootstrap_samples?: number;
    block_size_sessions?: number;
    declared_total_trials?: number;
    deflated_sharpe_benchmark_annualized?: number;
    reality_check_p_value?: number | null;
    reality_check_threshold_crossed?: boolean | null;
    claim_allowed?: boolean;
    statistical_significance_claim?: null;
    automatic_selection?: null;
  };
  forward_validation?: {
    status?: string;
    policy?: string;
    chain_verified?: boolean;
    ledger_records?: number;
    current_forecast_id?: string | null;
    current_issued_as_of?: string | null;
    horizons_sessions?: number[];
    entry_cost_bps?: number;
    complete_evaluations?: number;
    pending_evaluations?: number;
    ledger_assurance?: string;
    automatic_promotion?: null;
    recommendation?: null;
  };
  latest_portfolio?: {
    decision_date?: string;
    effective_date?: string;
    status?: string;
    positions?: PortfolioPosition[];
  };
}

export interface StrategyComparisonRow extends JsonRecord {
  strategy_id: string;
  label: string;
  status: string;
  requires_fundamentals: boolean;
  cagr?: number | null;
  sharpe_zero_risk_free?: number | null;
  max_drawdown?: number | null;
  annualized_turnover?: number | null;
  common_window_cagr?: number | null;
  common_window_sharpe?: number | null;
  common_window_max_drawdown?: number | null;
  common_window_annualized_turnover?: number | null;
  common_window_observations?: number | null;
  rebalance_dates?: number;
}

export interface FundamentalPitRow extends JsonRecord {
  decision_date: string;
  symbol: string;
  fundamental_period_end: string;
  fundamental_filed_date: string;
  fundamental_available_date: string;
  fundamental_source_hashes: string;
}

export interface QuantMonitoring extends JsonRecord {
  status?: string;
  baseline?: string;
  previous_run_id?: string | null;
  alerts?: Array<{ id?: string; severity?: string; detail?: unknown }>;
}

export interface CapacitySummaryRow extends JsonRecord {
  strategy_id: string;
  aum_usd: number;
  status: string;
  trade_rows: number;
  covered_trade_rows: number;
  coverage_fraction: number;
  participation_limit: number;
  p95_participation_rate?: number | null;
  max_participation_rate?: number | null;
  breach_rows: number;
  breach_fraction?: number | null;
  minimum_implied_aum_at_limit_usd?: number | null;
  recommendation?: null;
}

export interface RobustnessCostRow extends JsonRecord {
  strategy_id: string;
  scenario_id: string;
  transaction_cost_bps: number;
  is_base_cost: boolean;
  observations: number;
  cagr?: number | null;
  sharpe_zero_risk_free?: number | null;
  max_drawdown?: number | null;
  annualized_turnover?: number | null;
  cagr_delta_vs_base?: number | null;
  sharpe_delta_vs_base?: number | null;
  automatic_selection?: null;
  recommendation?: null;
}

export interface StatisticalEvidenceRow extends JsonRecord {
  strategy_id: string;
  status: string;
  oos_observations: number;
  oos_folds: number;
  oos_start_date?: string | null;
  oos_end_date?: string | null;
  annualized_geometric_return?: number | null;
  annualized_volatility?: number | null;
  sharpe_zero_risk_free?: number | null;
  return_ci_lower?: number | null;
  return_ci_upper?: number | null;
  sharpe_ci_lower?: number | null;
  sharpe_ci_upper?: number | null;
  probabilistic_sharpe_vs_zero?: number | null;
  deflated_sharpe_benchmark_annualized?: number | null;
  deflated_sharpe_probability?: number | null;
  automatic_selection?: null;
  recommendation?: null;
}

export interface ForwardEvaluationRow extends JsonRecord {
  forecast_id: string;
  sequence: number;
  strategy_id: string;
  issued_as_of: string;
  source_decision_date: string;
  horizon_sessions: number;
  status: string;
  sessions_available: number;
  sessions_required: number;
  incomplete_sessions: number;
  evaluation_start_date?: string | null;
  evaluation_end_date?: string | null;
  partial_realized_return?: number | null;
  realized_return?: number | null;
  annualized_realized_return?: number | null;
  entry_cost_bps: number;
  automatic_promotion?: null;
  recommendation?: null;
}

export interface StatusResponse {
  schema_version: number;
  system: SystemStatus;
  watchlist: WatchlistSummary;
  quant: QuantSummary | null;
  stage2_audit: JsonRecord | null;
  daily: JsonRecord | null;
  operations?: ResearchOpsSummary | null;
  decision_journal?: DecisionJournalSummary | null;
  work_queue?: ResearchWorkQueueSummary | null;
}

export interface ResearchOpsAlert extends JsonRecord {
  id: string;
  severity: "critical" | "warning" | "info" | string;
  message: string;
  action: string;
  blocking: boolean;
}

export interface ResearchOpsSummary extends JsonRecord {
  run_id: string;
  status: string;
  as_of: string;
  started_at?: string;
  completed_at?: string;
  latest_quant_run_id?: string | null;
  alerts: {
    total: number;
    critical: number;
    warning: number;
    info: number;
  };
  research_ready: boolean;
  investment_ready: false;
  live_trading: false;
  idempotent_replay?: boolean;
  shadow_portfolio?: ShadowPortfolioSummary | null;
  decision_journal?: DecisionJournalSummary | null;
  work_queue?: ResearchWorkQueueSummary | null;
}

export interface ResearchWorkQueueSummary extends JsonRecord {
  run_id: string;
  status: string;
  policy: "proposal_only_no_autonomous_execution" | string;
  as_of: string;
  tasks_total: number;
  tasks_dropped_by_limit?: number;
  priority: { high: number; medium: number; low: number };
  capabilities: {
    human_review: number;
    local_llm_cited_draft: number;
    system_wait: number;
  };
  local_llm_candidates: number;
  local_llm_batch_limit?: number;
  tasks_executed: 0;
  automatic_execution: null;
  code_changes: 0;
  network_requests: 0;
  broker_connected: false;
  credentials_used: false;
  orders_sent: 0;
  recommendation: null;
  investment_ready: false;
  live_trading: false;
}

export interface ResearchWorkTask extends JsonRecord {
  task_id: string;
  status: "proposed" | "waiting_external" | string;
  priority: "high" | "medium" | "low" | string;
  source_kind: string;
  ticker?: string | null;
  title: string;
  detail?: string;
  capability: "human_review" | "local_llm_cited_draft" | "system_wait" | string;
  delegable_to_local_model?: boolean;
  human_review_required: true;
  automatic_execution: false;
}

export interface ResearchWorkQueueResponse extends JsonRecord {
  schema_version: number;
  run_id: string;
  summary: ResearchWorkQueueSummary;
  tasks: ResearchWorkTask[];
  sources: JsonRecord[];
  audit: JsonRecord;
  manifest: JsonRecord;
  tasks_executed: 0;
  automatic_execution: null;
  orders_sent: 0;
  investment_ready: false;
  live_trading: false;
}

export interface DecisionJournalSummary extends JsonRecord {
  run_id: string;
  status: string;
  as_of: string;
  hypotheses_total: number;
  open_hypotheses: number;
  resolved_hypotheses: number;
  met_hypotheses?: number;
  not_met_hypotheses?: number;
  needs_definition?: number;
  scored_resolutions: number;
  unscored_resolutions?: number;
  sample_status: string;
  minimum_scored_resolutions: number;
  mean_brier_score?: number | null;
  mean_log_loss?: number | null;
  observed_hit_rate?: number | null;
  mean_confidence?: number | null;
  calibration_claim: null;
  automatic_conclusion: null;
  recommendation: null;
  investment_ready: false;
  live_trading: false;
}

export interface DecisionHypothesis extends JsonRecord {
  hypothesis_id: string;
  ticker: string;
  statement?: string;
  status: string;
  confidence_probability?: number | null;
  outcome?: number | null;
  scorable: boolean;
  evidence_ids?: string[];
}

export interface DecisionJournalResponse extends JsonRecord {
  schema_version: number;
  run_id: string;
  summary: DecisionJournalSummary;
  hypotheses: DecisionHypothesis[];
  calibration: JsonRecord;
  audit: JsonRecord;
  manifest: JsonRecord;
  calibration_claim: null;
  recommendation: null;
  investment_ready: false;
  live_trading: false;
}

export interface ShadowPortfolioSummary extends JsonRecord {
  run_id?: string;
  status: string;
  as_of?: string;
  accounts: number;
  active_accounts: number;
  awaiting_entry_accounts: number;
  ledger_events?: number;
  events_appended?: number;
  initial_notional_usd: number;
  entry_fee_bps?: number;
  buy_slippage_bps?: number;
  broker_connected: false;
  credentials_used?: false;
  orders_sent: 0;
  investment_ready?: false;
  live_trading?: false;
}

export interface ResearchOpsHealth extends JsonRecord {
  status: string;
  as_of: string;
  warehouse: { available: boolean; path?: string; error?: string };
  market_data: {
    status: string;
    latest_date?: string | null;
    age_calendar_days?: number | null;
    symbols?: number;
    rows?: number;
  };
  forward_ledger: {
    status: string;
    chain_verified: boolean;
    records?: number | null;
    latest_forecast_id?: string | null;
  };
  disk: { free_gb?: number | null; minimum_free_gb?: number };
}

export interface ResearchOpsResponse extends JsonRecord {
  schema_version: number;
  run_id: string;
  summary: ResearchOpsSummary;
  health: ResearchOpsHealth;
  alerts: ResearchOpsAlert[];
  audit: JsonRecord;
  manifest: JsonRecord;
  research_only: true;
  investment_ready: false;
  live_trading: false;
}

export interface ResearchOpsRunsResponse {
  schema_version: number;
  count: number;
  runs: ResearchOpsSummary[];
  research_only: true;
  investment_ready: false;
  live_trading: false;
}

export interface CompanyRow extends JsonRecord {
  ticker: string;
  company_name: string;
  company_ready: boolean;
  research_readiness: string;
  research_as_of: string;
  valuation_status: string;
  thesis_status: string;
  thesis_version: number;
  open_questions: number;
  alerts: number;
  high_alerts: number;
  market_start: string;
  market_end: string;
  market_rows: number;
}

export interface WatchlistResponse {
  schema_version: number;
  generated_at: string;
  summary: WatchlistSummary;
  companies: CompanyRow[];
}

export interface CompanyResponse extends JsonRecord {
  schema_version: number;
  ticker: string;
  terminal: CompanyRow | null;
  research: JsonRecord;
  resources: string[];
  artifact_id: string;
  research_only: boolean;
  recommendation: null;
  live_trading: boolean;
}

export interface ResourceResponse<T = JsonRecord[]> {
  schema_version: number;
  resource: string;
  meta?: {
    total: number;
    offset: number;
    limit: number;
    returned: number;
    has_more: boolean;
  };
  data: T;
}

export interface QuantRunsResponse {
  schema_version: number;
  count: number;
  runs: QuantSummary[];
}

export interface QuantRunResponse extends JsonRecord {
  schema_version: number;
  run_id: string;
  summary: QuantSummary;
  metrics: JsonRecord;
  validation: JsonRecord;
  stress_tests: JsonRecord;
  audit: JsonRecord;
  latest_portfolio: JsonRecord;
  manifest: JsonRecord;
  config: JsonRecord;
  dataset: JsonRecord;
  strategy_registry: JsonRecord;
  tournament: JsonRecord;
  monitoring: QuantMonitoring;
  universe_contract: JsonRecord;
  capacity: JsonRecord;
  evidence_contract: JsonRecord;
  statistical_evidence: JsonRecord;
  forward_validation: JsonRecord;
  forward_record: JsonRecord;
  tables: string[];
  investment_ready: false;
  live_trading: false;
}

export interface EquityPoint extends JsonRecord {
  date: string;
  equity: number;
  net_return?: number;
}

export interface AuditResponse {
  schema_version: number;
  stage: number;
  audit: JsonRecord;
}

export interface AutomationResponse {
  schema_version: number;
  count: number;
  runs: JsonRecord[];
}

export type DataMode = "live" | "demo";
