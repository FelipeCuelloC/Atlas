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
  security_lifecycle?: {
    status?: string;
    verified_exit_events?: number;
    forced_primary_exits?: number;
    liquidation_policy?: string | null;
    recommendation?: null;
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
  optimization?: {
    status?: string;
    policy?: string;
    strategy_id?: string;
    decision_count?: number;
    training_sessions?: number;
    asset_max_weight?: number;
    sector_max_weight?: number;
    design_aum_usd?: number;
    metrics?: QuantMetrics;
    automatic_selection?: null;
    recommendation?: null;
  };
  execution_impact?: {
    status?: string;
    policy?: string;
    trade_scenarios?: number;
    intraday_bucket_rows?: number;
    coverage_fraction?: number;
    observed_intraday_data?: false;
    orders_created?: 0;
    recommendation?: null;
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

export interface OptimizationDiagnosticRow extends JsonRecord {
  decision_date: string;
  status: string;
  training_start?: string | null;
  training_end?: string | null;
  training_observations: number;
  eligible_symbols: number;
  optimized_symbols: number;
  maximum_weight?: number | null;
  maximum_sector_weight?: number | null;
  weighted_volatility?: number | null;
  volatility_limit?: number | null;
  maximum_participation_at_design_aum?: number | null;
  constraints_passed: boolean;
  recommendation?: null;
}

export interface ExecutionImpactSummaryRow extends JsonRecord {
  strategy_id: string;
  scenario_id: string;
  aum_usd: number;
  trade_rows: number;
  total_notional_usd: number;
  expected_cost_usd: number;
  mean_expected_cost_bps: number;
  maximum_expected_cost_bps: number;
  p95_participation_rate: number;
  maximum_participation_rate: number;
  breach_rows: number;
  breach_fraction: number;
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

export interface SearchBudget {
  status: string;
  declared_quant_trials: number;
  lab_portfolio_trials: number;
  effective_trials_lower_bound: number;
  reason: string;
}

export interface ReferenceStatus {
  chain_verified: boolean;
  counts_for_promotion: false;
  pairs: {
    pair_id: string;
    decision_date: string;
    sealed_at: string;
    eligible_sessions: number;
    missing_sessions: string[];
    primary_return: number | null;
    equal_return: number | null;
    excess_return: number | null;
  }[];
}

export interface EconomicBrainStatus {
  status: string;
  horizons_months: number[];
  live_probabilities_available: false;
  events: { event_id: string; question: string; definition: string; resolution: string; reason: string;
    horizons: { months: number; probability: number | null }[] }[];
}

export interface StatusResponse {
  schema_version: number;
  system: SystemStatus;
  watchlist: WatchlistSummary;
  quant: QuantSummary | null;
  stage2_audit: JsonRecord | null;
  daily: JsonRecord | null;
  operations?: ResearchOpsSummary | null;
  phase4?: Phase4Summary | null;
  decision_journal?: DecisionJournalSummary | null;
  work_queue?: ResearchWorkQueueSummary | null;
  research_drafts?: ResearchDraftSummary | null;
  draft_preflight?: DraftPreflightSummary | null;
  world?: WorldSummary | null;
  world_agents?: WorldAgentSummary | null;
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
  research_drafts?: ResearchDraftSummary | null;
}

export interface ResearchDraftSummary extends JsonRecord {
  run_id: string;
  status: "complete" | "partial" | string;
  policy: "local_cited_drafts_human_review_only" | string;
  as_of: string;
  queue_run_id: string;
  attempt_number: number;
  maximum_attempts_per_queue: number;
  model: string;
  endpoint_scope: "loopback_only";
  delegable_tasks_available: number;
  tasks_selected: number;
  model_requests: number;
  drafts_created: number;
  drafts_rejected: number;
  review_pending: number;
  accepted_drafts: 0;
  work_tasks_completed: 0;
  loopback_requests: number;
  external_network_requests: 0;
  code_changes: 0;
  credentials_used: false;
  broker_connected: false;
  orders_sent: 0;
  automatic_acceptance: null;
  recommendation: null;
  investment_ready: false;
  live_trading: false;
}

export interface ResearchDraftObservation extends JsonRecord {
  text: string;
  fragment_ids: string[];
}

export interface LocalResearchDraft extends JsonRecord {
  task_id: string;
  ticker: string;
  research_question: string;
  status: "draft_unreviewed";
  model: string;
  overview: string;
  observations: ResearchDraftObservation[];
  questions: string[];
  review_status: "pending_human_review";
  human_review_required: true;
  accepted: false;
  work_task_completed: false;
  automatic_execution: false;
  evidence_binding_status?: "queue_sealed" | "batch_sealed_legacy_queue";
  recommendation: null;
}

export interface ResearchDraftResponse extends JsonRecord {
  schema_version: number;
  run_id: string;
  summary: ResearchDraftSummary;
  drafts: LocalResearchDraft[];
  errors: JsonRecord[];
  audit: JsonRecord;
  manifest: JsonRecord;
  accepted_drafts: 0;
  work_tasks_completed: 0;
  external_network_requests: 0;
  orders_sent: 0;
  investment_ready: false;
  live_trading: false;
}

export interface DraftPreflightSummary extends JsonRecord {
  run_id: string;
  status: "ready" | "blocked" | string;
  policy: "deterministic_evidence_relevance_preflight_only" | string;
  as_of: string;
  queue_run_id: string;
  tasks_inspected: number;
  tasks_ready: number;
  tasks_blocked: number;
  tasks_planned: number;
  tasks_deferred: number;
  planner_policy: string;
  average_question_term_coverage: number;
  minimum_question_term_coverage_observed: number;
  best_relevance_score_observed: number;
  model_requests: 0;
  external_network_requests: 0;
  orders_sent: 0;
  investment_ready: false;
  live_trading: false;
}

export interface DraftPreflightResponse extends JsonRecord {
  schema_version: number;
  run_id: string;
  summary: DraftPreflightSummary;
  evidence_packages: JsonRecord[];
  audit: JsonRecord;
  manifest: JsonRecord;
  model_requests: 0;
  external_network_requests: 0;
  orders_sent: 0;
  investment_ready: false;
  live_trading: false;
}

export interface DraftReviewMetrics extends JsonRecord {
  reviews_total: number;
  useful_reviews: number;
  needs_revision_reviews: number;
  rejected_reviews: number;
  useful_rate: number | null;
  citation_checks: number;
  citation_pass_rate: number | null;
  relevance_checks: number;
  relevance_pass_rate: number | null;
  factual_checks: number;
  factual_pass_rate: number | null;
  total_minutes_saved: number;
  mean_minutes_saved: number | null;
  minimum_reviews_for_quality_rate: number;
  sample_status: "insufficient_sample" | "descriptive_sample_available" | string;
  quality_claim: null;
  recommendation: null;
  investment_ready: false;
  live_trading: false;
}

export interface HumanDraftReview extends JsonRecord {
  review_id: string;
  draft_run_id: string;
  task_id: string;
  ticker?: string | null;
  verdict: "useful" | "needs_revision" | "rejected";
  citation_check: "pass" | "fail" | "not_checked";
  relevance_check: "pass" | "fail" | "not_checked";
  factual_check: "pass" | "fail" | "not_checked";
  minutes_saved: number;
  human_confirmed: true;
  source_draft_accepted: false;
  work_task_completed: false;
}

export interface DraftReviewResponse extends JsonRecord {
  schema_version: number;
  status: "complete" | "awaiting_human_review" | string;
  policy: "explicit_human_draft_quality_measurement_only" | string;
  latest_review: HumanDraftReview | null;
  metrics: DraftReviewMetrics;
  audit: JsonRecord | null;
  source_drafts_accepted: 0;
  work_tasks_completed: 0;
  external_network_requests: 0;
  orders_sent: 0;
  investment_ready: false;
  live_trading: false;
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

export interface Phase4Summary extends JsonRecord {
  run_id: string;
  status: "collecting_evidence" | string;
  as_of: string;
  paper_sessions: number;
  prospective_eligible_sessions: number;
  session_continuity_passed: boolean;
  expected_paper_sessions: number;
  missing_paper_sessions: number;
  paper_session_capture_rate: number;
  reconciliation_passed: boolean;
  paper_operation_permitted: boolean;
  promotion_status: string;
  pilot_review_ready: boolean;
  automatic_promotion: false;
  pilot_authorized: false;
  live_execution_enabled: false;
  orders_sent: 0;
  live_trading: false;
}

export interface SessionContinuitySummary extends JsonRecord {
  status: "continuous" | "gap_detected" | string;
  forecasts_seen: number;
  expected_sessions: number;
  captured_eligible_sessions: number;
  ineligible_sessions: number;
  missing_sessions: number;
  market_data_gap_sessions: number;
  capture_rate: number;
  blocking_checks_passed: boolean;
  backfill_counts_as_maturity: false;
  orders_sent: 0;
}

export interface PaperSessionSummary extends JsonRecord {
  status: string;
  forecasts_seen: number;
  distinct_market_sessions: number;
  prospective_eligible_sessions: number;
  mature_forecasts: number;
  minimum_mature_sessions: number;
  minimum_mature_forecasts: number;
  latest_market_date?: string | null;
  orders_sent: 0;
}

export interface Phase4Diagnostics {
  status: string;
  as_of: string;
  read_only: true;
  calendar_version: string;
  evidence_fingerprint: string;
  ledgers: Record<string, { chain_verified: boolean; records: number | null }>;
  continuity: {
    status: string;
    blocking_checks_passed: boolean;
    missing_sessions?: number;
    captured_eligible_sessions?: number;
    excluded_entry_sessions?: number;
    ineligible_sessions?: number;
  };
  market: {
    status: string;
    required_market_date: string | null;
    global_latest_date?: string | null;
    positions: { symbol: string; latest_date: string | null; missing_return_dates: string[]; return_available: boolean }[];
  };
  operational_artifacts: { component: string; status: string; current: boolean }[];
  rejected_forecasts?: { forecast_id: string; reason: string }[];
  quarantined_forecasts?: { forecast_id: string; reason_code: string; quarantined_at: string }[];
  closed_accounts?: { forecast_id: string; reason: string; close_date: string; counts_toward_gate: boolean }[];
  limit_coherence?: { status: string; violations: string[] };
  actions: { code: string; message: string }[];
  maturity: {
    eligible_by_forecast: Record<string, number>;
    mature_forecasts: number;
    minimum_sessions_per_forecast: number;
    complete_forward_evaluations: number;
    observation_span_calendar_days: number;
  };
  orders_sent: 0;
  live_trading: false;
  investment_ready: false;
  recommendation: null;
}

export interface PaperReconciliationSummary extends JsonRecord {
  status: string;
  blocking_checks_passed: boolean;
  events_replayed: number;
  discrepancies: number;
}

export interface OperationalControlSummary extends JsonRecord {
  status: string;
  paper_kill_switch_engaged: boolean;
  hard_limits_passed: boolean;
  paper_operation_permitted: boolean;
  session_continuity_passed: boolean;
  missing_paper_sessions: number;
  paper_session_capture_rate: number;
  breaches: number;
  active_accounts: number;
  aggregate_notional_usd: number;
  live_execution_enabled: false;
}

export interface PromotionSummary extends JsonRecord {
  status: string;
  eligible_sessions: number;
  mature_forecasts: number;
  complete_forward_evaluations: number;
  observation_span_calendar_days: number;
  evidence_ready: boolean;
  operator_roles_ready: boolean;
  session_continuity_passed: boolean;
  missing_paper_sessions: number;
  paper_session_capture_rate: number;
  approvals_complete: boolean;
  pilot_review_ready: boolean;
  proposed_pilot_notional_usd: number;
  automatic_promotion: false;
  pilot_authorized: false;
}

export interface PromotionRequirement extends JsonRecord {
  id: string;
  passed: boolean;
  required: number | boolean;
  actual: number | boolean | null;
  blocking: boolean;
}

export interface OperatorIdentityStatus extends JsonRecord {
  status: string;
  policy: string;
  chain_verified: boolean;
  ledger_events: number;
  roles: JsonRecord;
  roles_ready_for_pilot_review: boolean;
  raw_identity_exposed: false;
}

export interface Phase4Response extends JsonRecord {
  schema_version: number;
  run_id: string;
  summary: Phase4Summary;
  paper_sessions: PaperSessionSummary;
  session_continuity: SessionContinuitySummary;
  reconciliation: PaperReconciliationSummary;
  controls: OperationalControlSummary;
  promotion: PromotionSummary;
  requirements: PromotionRequirement[];
  breaches: JsonRecord[];
  permissions: JsonRecord;
  operator_identity: OperatorIdentityStatus;
  audit: JsonRecord;
  manifest: JsonRecord;
  automatic_promotion: false;
  pilot_authorized: false;
  orders_sent: 0;
  investment_ready: false;
  live_trading: false;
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
  optimization: JsonRecord;
  execution_impact: JsonRecord;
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

export interface WorldCounts extends JsonRecord {
  sources: number;
  entities: number;
  relations: number;
  events: number;
  event_links?: number;
  macro_observations?: number;
  trade_flows: number;
  exposures: number;
  entity_risk_summaries?: number;
}

export interface WorldSummary extends JsonRecord {
  run_id: string;
  status: string;
  observed_at: string;
  policy?: string;
  providers: string[];
  counts: WorldCounts;
  entity_types?: Record<string, number>;
  blocking_checks_passed: boolean;
  research_ready: boolean;
  research_only: true;
  recommendation: null;
  investment_ready: false;
  live_trading: false;
  orders_sent: 0;
}

export interface WorldRiskRow extends JsonRecord {
  entity_id: string;
  entity_name: string;
  entity_type: string;
  event_count: number;
  adverse_exposure: number;
  opportunity_exposure: number;
  net_pressure: number;
  maximum_single_exposure: number;
  top_event_id: string;
  as_of: string;
}

export interface WorldEventRow extends JsonRecord {
  event_id: string;
  event_time: string;
  event_type: string;
  severity: number;
  title: string;
  tone: number;
  source_url?: string;
  status?: string;
}

export interface WorldTradeFlowRow extends JsonRecord {
  reporter_iso3: string;
  partner_iso3: string;
  commodity_code: number | string;
  commodity_name: string;
  period: number | string;
  bilateral_value_usd?: number | null;
  bilateral_share: number;
  confidence: number;
  status: string;
}

export interface WorldProposal extends JsonRecord {
  proposal_id: string;
  agent_id: string;
  agent_name: string;
  status: "proposed_for_review" | string;
  overview: string;
  evidence_ids: string[];
  human_review_required: true;
  accepted: false;
  work_completed: false;
  recommendation: null;
  model_status?: string;
  model?: string | null;
}

export interface WorldAgentSummary extends JsonRecord {
  run_id: string;
  world_run_id: string;
  status: string;
  agents: number;
  proposals: number;
  evidence_items: number;
  model_requests: number;
  model_successes: number;
  model_failures: number;
  human_review_required: true;
  accepted_proposals: 0;
  work_completed: 0;
  orders_sent: 0;
  investment_ready: false;
  live_trading: false;
}

export interface WorldAgentResponse extends JsonRecord {
  schema_version: number;
  run_id: string;
  summary: WorldAgentSummary;
  proposals: WorldProposal[];
  evidence_packages: JsonRecord[];
  audit: JsonRecord;
  manifest: JsonRecord;
  research_only: true;
  human_review_required: true;
  accepted_proposals: 0;
  work_completed: 0;
  recommendation: null;
  investment_ready: false;
  live_trading: false;
}

export interface WorldResponse extends JsonRecord {
  schema_version: number;
  run_id: string;
  summary: WorldSummary;
  audit: JsonRecord;
  manifest: JsonRecord;
  config: JsonRecord;
  risk_summary: WorldRiskRow[];
  events: WorldEventRow[];
  trade_flows: WorldTradeFlowRow[];
  world_agents: WorldAgentResponse | null;
  tables: string[];
  research_only: true;
  recommendation: null;
  investment_ready: false;
  live_trading: false;
}

export interface MonitorRow {
  symbol: string;
  name?: string | null;
  last_date: string | null;
  close: number | null;
  chg_1d?: number | null;
  chg_5d?: number | null;
  chg_21d?: number | null;
  chg_63d?: number | null;
  chg_252d?: number | null;
  vol_21d?: number | null;
  vol_252d?: number | null;
  from_52w_high?: number | null;
  from_52w_low?: number | null;
  volume?: number | null;
  volume_vs_21d?: number | null;
  sessions_behind: number | null;
  model_weight?: number | null;
  factor_score?: number | null;
  readiness?: string | null;
  research_as_of?: string | null;
  open_questions?: number | null;
  alerts?: number | null;
  spark: number[];
}

export interface AttentionItem {
  severity: "critical" | "warning" | "info";
  code: string;
  message: string;
  job: string | null;
  symbol?: string;
}

export interface MonitorResponse {
  generated_at: string;
  warehouse: "ok" | "busy" | "missing";
  expected_session: string | null;
  rows: MonitorRow[];
  model: { run_id?: string | null; as_of?: string | null; decision_date?: string | null; strategy?: string | null };
  attention: AttentionItem[];
}

export interface JobStepState {
  label: string;
  status: "pending" | "running" | "ok" | "failed" | "skipped" | "interrupted";
  exit_code: number | null;
}

export interface JobRun {
  run_id: string;
  job_id: string;
  label: string;
  status: "running" | "succeeded" | "failed" | "interrupted";
  started_at: string;
  finished_at: string | null;
  exit_code: number | null;
  step_index: number;
  steps: JobStepState[];
  elapsed_seconds?: number;
  error?: string;
}

export interface JobSpec {
  job_id: string;
  label: string;
  description: string;
  steps: string[];
  network: boolean;
  writes: string;
  typical_minutes: number;
  /** El servidor decide: true si el trabajo está congelado por el foco del proyecto. */
  frozen?: boolean;
  group?: "tes" | "legacy";
  frozen_reason?: string | null;
}

export interface ScheduledTask {
  name: string;
  state: string;
  last_run: string | null;
  last_result: number | null;
  next_run: string | null;
}

export interface ActivityResponse {
  observed_at: string;
  state: "running" | "external" | "idle";
  running: JobRun | null;
  external_running: string[];
  last_finished: JobRun | null;
  recent: JobRun[];
  scheduled: ScheduledTask[];
  jobs_enabled: boolean;
  jobs_disabled_reason: string | null;
  catalog: JobSpec[];
  lab: LabStatus;
}

export interface LabStatus {
  state: "running" | "idle" | "paused_battery" | "waiting_job" | "budget_spent" | "error" | "stopped" | "stalled" | "never_started";
  worker_alive: boolean;
  updated_at: string | null;
  current: { family: string; name: string } | null;
  detail: string | null;
  pending: number | null;
  space: number | null;
  data_end: string | null;
}

export interface LabPortfolio {
  name: string;
  sharpe: number | null;
  benchmark_sharpe: number | null;
  annual_return: number | null;
  benchmark_annual_return: number | null;
  max_drawdown: number | null;
  annual_turnover: number | null;
  alpha_annual: number | null;
  alpha_t_stat: number | null;
  stress_alpha_annual: number | null;
  block_win_fraction: number | null;
  deflated_probability: number;
  status: "proposal_for_human_review" | "rejected";
  reasons: string[];
}

export interface LabDiversification {
  assets: number;
  effective_assets: number;
  average_volatility: number;
  average_correlation: number;
  portfolio_volatility: number;
  equal_weight_formula_volatility: number;
  systematic_floor: number;
  diversification_ratio: number;
}

export interface LabFindings {
  data_end: string | null;
  counts: {
    ledger_records: number;
    results: number;
    failed: number;
    distinct_experiments: number;
    portfolio_trials: number;
    proposals: number;
    refuted: number;
    refutation_attempts: number;
  };
  luck_sharpe_annual: number;
  bar: JsonRecord;
  proposals: LabPortfolio[];
  portfolios: LabPortfolio[];
  signals: (JsonRecord & { name: string; signal: string; horizon: number; universe: string })[];
  refutations: (JsonRecord & { name: string; strategy_id: string; attack: string; refuted?: boolean })[];
  risk: {
    garch: (JsonRecord & { symbol: string })[];
    betas: (JsonRecord & { symbol: string })[];
    diversification?: { equal_weight: LabDiversification; model_portfolio?: LabDiversification; model_holdings?: string[]; shrinkage: number };
    cointegration_scan?: { pairs_tested: number; pairs_passing_5pct: number; expected_by_chance: number; pairs: { pair: string; adf_t_stat: number; hedge_ratio: number; half_life_sessions: number | null }[] };
  };
}

export interface LabTrialsResponse {
  count: number;
  trials: { sequence: number; recorded_at: string; family: string; name: string; status: string; duration_seconds: number | null; error: string | null; data_end: string }[];
}

export interface JobLogResponse {
  run: JobRun;
  log: string;
  truncated: boolean;
}
