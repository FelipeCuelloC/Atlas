import type {
  AutomationResponse,
  CompanyResponse,
  DecisionJournalResponse,
  CompanyRow,
  EquityPoint,
  JsonRecord,
  QuantRunResponse,
  QuantRunsResponse,
  ResearchOpsResponse,
  ResearchOpsRunsResponse,
  ResearchWorkQueueResponse,
  ResourceResponse,
  StrategyComparisonRow,
  FundamentalPitRow,
  CapacitySummaryRow,
  RobustnessCostRow,
  StatisticalEvidenceRow,
  ForwardEvaluationRow,
  StatusResponse,
  WatchlistResponse,
} from "./types";

const companies: CompanyRow[] = [
  ["AAPL", "Apple Inc.", 6699],
  ["MSFT", "Microsoft Corp.", 6699],
  ["GOOGL", "Alphabet Inc.", 5537],
  ["AMZN", "Amazon.com Inc.", 6699],
  ["META", "Meta Platforms, Inc.", 3585],
  ["NVDA", "NVIDIA Corp.", 6699],
  ["COST", "Costco Wholesale Corp.", 6699],
  ["HD", "Home Depot, Inc.", 6699],
  ["UNH", "UnitedHealth Group Inc.", 6699],
  ["CAT", "Caterpillar Inc.", 6699],
].map(([ticker, company_name, market_rows]) => ({
  ticker: ticker as string,
  company_name: company_name as string,
  market_rows: market_rows as number,
  company_ready: true,
  research_readiness: "research_grade",
  research_as_of: "2026-08-21",
  valuation_status: "ready",
  thesis_status: "draft_needs_human_review",
  thesis_version: ticker === "AAPL" ? 9 : 7,
  open_questions: ticker === "UNH" ? 4 : 8,
  alerts: 0,
  high_alerts: 0,
  market_start: ticker === "META" ? "2012-05-18" : "2000-01-03",
  market_end: "2026-08-21",
}));

export const demoWatchlist: WatchlistResponse = {
  schema_version: 1,
  generated_at: "2026-08-22T03:01:10Z",
  summary: {
    dossiers_ready: 10,
    research_ready: 10,
    research_partial: 0,
    open_alerts: 0,
    live_trading: false,
  },
  companies,
};

const demoQuantSummary = {
  run_id: "quant-demo-58fef32f",
  status: "complete",
  strategy: "factor_momentum_low_volatility",
  as_of: "2026-08-21",
  data_start: "2000-01-03",
  data_end: "2026-08-21",
  research_ready: true,
  investment_ready: false,
  live_trading: false,
  folds: 22,
  transaction_cost_bps: 5,
  universe: companies.map((company) => company.ticker),
  factor_metrics: {
    cagr: 0.2178567939,
    annualized_volatility: 0.2505298662,
    sharpe_zero_risk_free: 0.9138542122,
    max_drawdown: -0.6728825353,
    total_return: 152.7982098,
    annualized_turnover: 4.1813057012,
    total_cost_return_fraction: 0.0534153933,
    observations: 6426,
    start_date: "2001-02-01",
    end_date: "2026-08-21",
    status: "complete",
  },
  latest_portfolio: {
    decision_date: "2026-07-31",
    effective_date: "2026-08-03",
    status: "research_only",
    positions: [
      { symbol: "UNH", target_weight: 0.3951, factor_score: 0.8, score_rank: 1 },
      { symbol: "AAPL", target_weight: 0.319, factor_score: 0.7444, score_rank: 2 },
      { symbol: "GOOGL", target_weight: 0.2859, factor_score: 0.5889, score_rank: 3 },
    ],
  },
  known_limitations: [
    "El universo usa la lista actual y aún contiene sesgo de supervivencia.",
    "Los precios ajustados no conservan todavía vintages point-in-time.",
    "Los datos diarios no modelan impacto intradía ni capacidad.",
  ],
  tournament: {
    comparison_policy: "research_only_no_automatic_winner",
    strategy_count: 4,
    complete_strategies: 4,
    automatic_winner: null,
    fundamental_coverage: { complete_fraction: 0.82 },
    common_evaluation_window: { start_date: "2012-01-01", end_date: "2026-08-21" },
  },
  monitoring: { status: "stable", baseline: "compared", alerts: 0 },
  universe_contract: {
    universe_id: "atlas_us_large_cap_pilot",
    label: "Atlas US large-cap pilot",
    membership_mode: "current_snapshot_backfill",
    membership_records: 10,
    symbols: 10,
    survivorship_controlled: false,
    delistings_included: false,
    backfilled_current_snapshot: true,
    contract_sha256: "demo-universe",
  },
  capacity: {
    status: "complete",
    policy: "research_only_no_automatic_aum",
    aum_scenarios_usd: [100000, 1000000, 10000000],
    participation_limit: 0.01,
    strategy_scenarios: 12,
    fully_covered_scenarios: 12,
    automatic_aum: null,
  },
  robustness: {
    status: "complete",
    cost_scenarios_bps: [0, 5, 10, 25],
    strategy_scenarios: 16,
    automatic_selection: null,
  },
  evidence: {
    status: "complete",
    policy: "research_only_no_significance_or_selection_claim",
    registration_status: "retrospective_not_preregistered",
    prospective: false,
    prior_exposure_to_results: true,
    oos_folds: 22,
    common_oos_observations: 5544,
    complete_strategies: 4,
    confidence_level: 0.95,
    bootstrap_samples: 500,
    block_size_sessions: 21,
    declared_total_trials: 8,
    deflated_sharpe_benchmark_annualized: 0.18,
    reality_check_p_value: 0.08,
    reality_check_threshold_crossed: false,
    claim_allowed: false,
    statistical_significance_claim: null,
    automatic_selection: null,
  },
  forward_validation: {
    status: "tracking",
    policy: "research_only_append_only_no_orders",
    chain_verified: true,
    ledger_records: 1,
    current_forecast_id: "forward-2026-08-22-demo58fef32f",
    current_issued_as_of: "2026-08-22",
    horizons_sessions: [21, 63, 126],
    entry_cost_bps: 5,
    complete_evaluations: 0,
    pending_evaluations: 3,
    ledger_assurance: "hash-chained and rewrite-evident, not tamper-proof",
    automatic_promotion: null,
    recommendation: null,
  },
};

export const demoStatus: StatusResponse = {
  schema_version: 1,
  system: {
    status: "ready",
    research_only: true,
    investment_ready: false,
    live_trading: false,
  },
  watchlist: {
    ...demoWatchlist.summary,
    tickers: companies.map((company) => company.ticker),
    companies: companies.length,
    generated_at: demoWatchlist.generated_at,
  },
  quant: demoQuantSummary,
  stage2_audit: { status: "passed", checked_companies: 10 },
  daily: { status: "complete", as_of: "2026-08-21" },
};

export const demoQuantRuns: QuantRunsResponse = {
  schema_version: 1,
  count: 1,
  runs: [{ ...demoQuantSummary, metrics: demoQuantSummary.factor_metrics }],
};

export const demoQuantRun: QuantRunResponse = {
  schema_version: 1,
  run_id: demoQuantSummary.run_id,
  summary: demoQuantSummary,
  metrics: demoQuantSummary.factor_metrics,
  validation: { folds: 22, method: "purged_walk_forward", status: "passed" },
  stress_tests: {
    doubled_costs: { cagr: 0.2102, sharpe: 0.879 },
    delayed_execution: { cagr: 0.2021, sharpe: 0.846 },
  },
  audit: { temporal_integrity: "passed", deterministic: true },
  latest_portfolio: demoQuantSummary.latest_portfolio,
  manifest: { data_sha256: "demo", core_fingerprint: "demo" },
  config: { transaction_cost_bps: 5 },
  dataset: { rows: 64260, symbols: 10 },
  strategy_registry: { strategies: 4 },
  tournament: { comparison_policy: "research_only_no_automatic_winner" },
  monitoring: { status: "stable", baseline: "compared", alerts: [] },
  universe_contract: demoQuantSummary.universe_contract,
  capacity: { status: "complete", automatic_aum: null, recommendation: null },
  evidence_contract: { registration_status: "retrospective_not_preregistered" },
  statistical_evidence: { status: "complete", automatic_selection: null },
  forward_validation: { status: "tracking", ledger_records: 1, automatic_promotion: null },
  forward_record: { forecast_id: "forward-2026-08-22-demo58fef32f", live_trading: false },
  tables: ["equity", "baseline-monthly", "baseline-buy-hold", "folds", "trades", "strategy-comparison", "fundamentals-pit", "statistical-evidence", "forward-evaluations"],
  investment_ready: false,
  live_trading: false,
};

export const demoStrategyComparison: ResourceResponse<StrategyComparisonRow[]> = {
  schema_version: 1,
  resource: "strategy_comparison",
  data: [
    { strategy_id: "factor_momentum_low_volatility", label: "Momentum + baja volatilidad", status: "complete", requires_fundamentals: false, cagr: 0.218, sharpe_zero_risk_free: 0.91, max_drawdown: -0.673, annualized_turnover: 4.18, common_window_cagr: 0.20, common_window_sharpe: 0.88, common_window_max_drawdown: -0.55, common_window_annualized_turnover: 4.1, rebalance_dates: 306 },
    { strategy_id: "factor_momentum", label: "Momentum puro", status: "complete", requires_fundamentals: false, cagr: 0.201, sharpe_zero_risk_free: 0.84, max_drawdown: -0.69, annualized_turnover: 4.72, common_window_cagr: 0.21, common_window_sharpe: 0.92, common_window_max_drawdown: -0.57, common_window_annualized_turnover: 4.5, rebalance_dates: 306 },
    { strategy_id: "factor_low_volatility", label: "Baja volatilidad", status: "complete", requires_fundamentals: false, cagr: 0.164, sharpe_zero_risk_free: 0.77, max_drawdown: -0.55, annualized_turnover: 3.11, common_window_cagr: 0.15, common_window_sharpe: 0.76, common_window_max_drawdown: -0.45, common_window_annualized_turnover: 2.9, rebalance_dates: 306 },
    { strategy_id: "factor_quality_growth", label: "Calidad + crecimiento PIT", status: "complete", requires_fundamentals: true, cagr: 0.193, sharpe_zero_risk_free: 0.88, max_drawdown: -0.58, annualized_turnover: 3.64, common_window_cagr: 0.19, common_window_sharpe: 0.88, common_window_max_drawdown: -0.50, common_window_annualized_turnover: 1.5, rebalance_dates: 252 },
  ],
};

export const demoFundamentalsPit: ResourceResponse<FundamentalPitRow[]> = {
  schema_version: 1,
  resource: "fundamentals_pit",
  data: [
    { decision_date: "2026-07-31", symbol: "AAPL", fundamental_period_end: "2025-09-27", fundamental_filed_date: "2025-10-31", fundamental_available_date: "2025-11-01", fundamental_source_hashes: "demo-aapl" },
    { decision_date: "2026-07-31", symbol: "MSFT", fundamental_period_end: "2025-06-30", fundamental_filed_date: "2025-07-30", fundamental_available_date: "2025-07-31", fundamental_source_hashes: "demo-msft" },
  ],
};

export const demoCapacitySummary: ResourceResponse<CapacitySummaryRow[]> = {
  schema_version: 1,
  resource: "capacity_summary",
  data: [100000, 1000000, 10000000].map((aum, index) => ({
    strategy_id: "factor_momentum_low_volatility",
    aum_usd: aum,
    status: "complete",
    trade_rows: 860,
    covered_trade_rows: 860,
    coverage_fraction: 1,
    participation_limit: 0.01,
    p95_participation_rate: 0.00003 * 10 ** index,
    max_participation_rate: 0.00008 * 10 ** index,
    breach_rows: 0,
    breach_fraction: 0,
    minimum_implied_aum_at_limit_usd: 125000000,
    recommendation: null,
  })),
};

export const demoRobustnessCost: ResourceResponse<RobustnessCostRow[]> = {
  schema_version: 1,
  resource: "robustness_cost_scenarios",
  data: demoStrategyComparison.data.map((strategy) => ({
    strategy_id: strategy.strategy_id,
    scenario_id: "cost_25bps",
    transaction_cost_bps: 25,
    is_base_cost: false,
    observations: strategy.common_window_observations ?? 3893,
    cagr: (strategy.common_window_cagr ?? 0) - 0.018,
    sharpe_zero_risk_free: (strategy.common_window_sharpe ?? 0) - 0.08,
    max_drawdown: (strategy.common_window_max_drawdown ?? 0) - 0.01,
    annualized_turnover: strategy.common_window_annualized_turnover,
    cagr_delta_vs_base: -0.018,
    sharpe_delta_vs_base: -0.08,
    automatic_selection: null,
    recommendation: null,
  })),
};

export const demoStatisticalEvidence: ResourceResponse<StatisticalEvidenceRow[]> = {
  schema_version: 1,
  resource: "statistical_evidence_summary",
  data: demoStrategyComparison.data.map((strategy, index) => ({
    strategy_id: strategy.strategy_id,
    status: "complete",
    oos_observations: 5544,
    oos_folds: 22,
    oos_start_date: "2004-03-10",
    oos_end_date: "2026-08-21",
    annualized_geometric_return: (strategy.common_window_cagr ?? 0) - 0.012,
    annualized_volatility: 0.22 + index * 0.01,
    sharpe_zero_risk_free: (strategy.common_window_sharpe ?? 0) - 0.04,
    return_ci_lower: 0.05 + index * 0.005,
    return_ci_upper: 0.31 + index * 0.004,
    sharpe_ci_lower: 0.22 + index * 0.03,
    sharpe_ci_upper: 1.41 + index * 0.02,
    probabilistic_sharpe_vs_zero: 0.98,
    deflated_sharpe_benchmark_annualized: 0.18,
    deflated_sharpe_probability: 0.86 - index * 0.04,
    automatic_selection: null,
    recommendation: null,
  })),
};

export const demoForwardEvaluations: ResourceResponse<ForwardEvaluationRow[]> = {
  schema_version: 1,
  resource: "forward_evaluations",
  data: [21, 63, 126].map((horizon) => ({
    forecast_id: "forward-2026-08-22-demo58fef32f",
    sequence: 1,
    strategy_id: "factor_momentum_low_volatility",
    issued_as_of: "2026-08-22",
    source_decision_date: "2026-07-31",
    horizon_sessions: horizon,
    status: "pending",
    sessions_available: 0,
    sessions_required: horizon,
    incomplete_sessions: 0,
    evaluation_start_date: null,
    evaluation_end_date: null,
    partial_realized_return: null,
    realized_return: null,
    annualized_realized_return: null,
    entry_cost_bps: 5,
    automatic_promotion: null,
    recommendation: null,
  })),
};

function curve(multiplier: number, wobble: number): EquityPoint[] {
  return Array.from({ length: 72 }, (_, index) => {
    const year = 2001 + Math.floor(index / 3);
    const month = (index % 3) * 4 + 1;
    const trend = Math.exp(index * multiplier);
    const cycle = 1 + Math.sin(index * 0.82) * wobble - (index === 23 ? 0.38 : 0);
    return {
      date: `${year}-${String(month).padStart(2, "0")}-01`,
      equity: Math.max(0.55, trend * cycle),
    };
  });
}

export const demoEquity: ResourceResponse<EquityPoint[]> = {
  schema_version: 1,
  resource: "equity",
  meta: { total: 72, offset: 0, limit: 10000, returned: 72, has_more: false },
  data: curve(0.071, 0.08),
};

export const demoMonthly: ResourceResponse<EquityPoint[]> = {
  ...demoEquity,
  resource: "baseline_equal_weight_monthly",
  data: curve(0.061, 0.06),
};

export const demoBuyHold: ResourceResponse<EquityPoint[]> = {
  ...demoEquity,
  resource: "baseline_equal_weight_buy_hold",
  data: curve(0.064, 0.07),
};

export function demoCompany(ticker: string): CompanyResponse {
  const row = companies.find((company) => company.ticker === ticker) ?? companies[0];
  return {
    schema_version: 1,
    ticker: row.ticker,
    terminal: row,
    artifact_id: `research-${row.ticker}-demo`,
    resources: ["market", "financials", "evidence", "valuation", "alerts", "thesis"],
    research: {
      status: "research_grade",
      as_of: "2026-08-21",
      evidence_rows: 32,
      open_questions: row.open_questions,
      document_coverage: 0.92,
    },
    research_only: true,
    recommendation: null,
    live_trading: false,
  };
}

export function demoMarket(ticker: string): ResourceResponse<JsonRecord[]> {
  const base = ticker.charCodeAt(0) * 2.4;
  const data = Array.from({ length: 84 }, (_, index) => {
    const date = new Date(Date.UTC(2019, index, 1));
    const trend = base * (1 + index * 0.009);
    const adjusted_close = trend * (1 + Math.sin(index * 0.55) * 0.13);
    return { date: date.toISOString().slice(0, 10), adjusted_close, close: adjusted_close };
  });
  return {
    schema_version: 1,
    resource: "market_prices",
    meta: { total: data.length, offset: 0, limit: 10000, returned: data.length, has_more: false },
    data,
  };
}

export function demoEvidence(ticker: string): ResourceResponse<JsonRecord[]> {
  const data = [
    { filing_date: "2026-07-31", form: "10-Q", concept: "Revenue", value: 94036000000, unit: "USD", source: "SEC companyfacts", ticker },
    { filing_date: "2026-07-31", form: "10-Q", concept: "NetIncomeLoss", value: 23434000000, unit: "USD", source: "SEC companyfacts", ticker },
    { filing_date: "2026-04-30", form: "10-Q", concept: "Assets", value: 331495000000, unit: "USD", source: "SEC companyfacts", ticker },
    { filing_date: "2025-10-31", form: "10-K", concept: "OperatingCashFlow", value: 118254000000, unit: "USD", source: "SEC companyfacts", ticker },
  ];
  return {
    schema_version: 1,
    resource: "evidence",
    meta: { total: data.length, offset: 0, limit: 10000, returned: data.length, has_more: false },
    data,
  };
}

export const demoDecisionJournal: DecisionJournalResponse = {
  schema_version: 1,
  run_id: "decisions-20260822-demo",
  summary: {
    run_id: "decisions-20260822-demo",
    status: "complete",
    as_of: "2026-08-22",
    hypotheses_total: 6,
    open_hypotheses: 4,
    resolved_hypotheses: 2,
    met_hypotheses: 1,
    not_met_hypotheses: 1,
    scored_resolutions: 2,
    unscored_resolutions: 0,
    sample_status: "insufficient_resolved_sample",
    minimum_scored_resolutions: 30,
    mean_brier_score: 0.125,
    mean_log_loss: 0.39,
    observed_hit_rate: 0.5,
    mean_confidence: 0.65,
    calibration_claim: null,
    automatic_conclusion: null,
    recommendation: null,
    investment_ready: false,
    live_trading: false,
  },
  hypotheses: [
    { hypothesis_id: "demo-1", ticker: "AAPL", statement: "Margen estable", status: "met", confidence_probability: 0.75, outcome: 1, scorable: true, evidence_ids: ["DEMO-1"] },
    { hypothesis_id: "demo-2", ticker: "MSFT", statement: "Crecimiento supera el umbral", status: "not_met", confidence_probability: 0.55, outcome: 0, scorable: true, evidence_ids: ["DEMO-2"] },
  ],
  calibration: { scored_resolutions: 2, sample_threshold_met: false, calibration_claim: null },
  audit: { blocking_checks_passed: true },
  manifest: { artifact_sha256: {} },
  calibration_claim: null,
  recommendation: null,
  investment_ready: false,
  live_trading: false,
};

export const demoAutomation: AutomationResponse = {
  schema_version: 1,
  count: 3,
  runs: [
    { as_of: "2026-08-21", status: "complete", companies: 10, warnings: 0 },
    { as_of: "2026-08-20", status: "complete", companies: 10, warnings: 0 },
    { as_of: "2026-08-19", status: "complete", companies: 10, warnings: 1 },
  ],
};

export const demoOperationsLatest: ResearchOpsResponse = {
  schema_version: 1,
  run_id: "ops-20260822T210000000000Z-demo",
  summary: {
    run_id: "ops-20260822T210000000000Z-demo",
    status: "complete",
    as_of: "2026-08-22",
    latest_quant_run_id: "quant-20260822T205900000000Z-demo",
    alerts: { total: 0, critical: 0, warning: 0, info: 0 },
    research_ready: true,
    investment_ready: false,
    live_trading: false,
    shadow_portfolio: {
      run_id: "shadow-20260822-demo",
      status: "tracking",
      as_of: "2026-08-22",
      accounts: 1,
      active_accounts: 0,
      awaiting_entry_accounts: 1,
      ledger_events: 1,
      events_appended: 1,
      initial_notional_usd: 100000,
      entry_fee_bps: 5,
      buy_slippage_bps: 2,
      broker_connected: false,
      credentials_used: false,
      orders_sent: 0,
      investment_ready: false,
      live_trading: false,
    },
    work_queue: {
      run_id: "work-20260822-demo",
      status: "complete",
      policy: "proposal_only_no_autonomous_execution",
      as_of: "2026-08-22",
      tasks_total: 5,
      priority: { high: 1, medium: 3, low: 1 },
      capabilities: { human_review: 2, local_llm_cited_draft: 2, system_wait: 1 },
      local_llm_candidates: 2,
      tasks_executed: 0,
      automatic_execution: null,
      code_changes: 0,
      network_requests: 0,
      broker_connected: false,
      credentials_used: false,
      orders_sent: 0,
      recommendation: null,
      investment_ready: false,
      live_trading: false,
    },
  },
  health: {
    status: "healthy",
    as_of: "2026-08-22",
    warehouse: { available: true },
    market_data: {
      status: "fresh",
      latest_date: "2026-08-21",
      age_calendar_days: 1,
      symbols: 10,
      rows: 65540,
    },
    forward_ledger: {
      status: "verified",
      chain_verified: true,
      records: 1,
      latest_forecast_id: "forward-2026-08-22-demo",
    },
    disk: { free_gb: 184.2, minimum_free_gb: 2 },
  },
  alerts: [],
  audit: { status: "complete", blocking_checks_passed: true },
  manifest: { artifact_sha256: {} },
  research_only: true,
  investment_ready: false,
  live_trading: false,
};

export const demoOperationsRuns: ResearchOpsRunsResponse = {
  schema_version: 1,
  count: 3,
  runs: [
    demoOperationsLatest.summary,
    { ...demoOperationsLatest.summary, run_id: "ops-20260821-demo", as_of: "2026-08-21" },
    { ...demoOperationsLatest.summary, run_id: "ops-20260820-demo", as_of: "2026-08-20" },
  ],
  research_only: true,
  investment_ready: false,
  live_trading: false,
};

export const demoWorkQueue: ResearchWorkQueueResponse = {
  schema_version: 1,
  run_id: "work-20260822-demo",
  summary: demoOperationsLatest.summary.work_queue!,
  tasks: [
    { task_id: "task-demo-1", status: "proposed", priority: "high", source_kind: "operations_alert", ticker: null, title: "Review a blocking data-quality alert", detail: "Human validation required before the next research cut.", capability: "human_review", human_review_required: true, automatic_execution: false },
    { task_id: "task-demo-2", status: "proposed", priority: "medium", source_kind: "research_question", ticker: "AAPL", title: "Verify the latest filing gap", detail: "Prepare a cited draft from already stored evidence.", capability: "local_llm_cited_draft", delegable_to_local_model: true, human_review_required: true, automatic_execution: false },
    { task_id: "task-demo-3", status: "proposed", priority: "medium", source_kind: "decision_gap", ticker: null, title: "Define the first measurable human hypothesis", detail: "A person must set the prior probability and evidence identifiers.", capability: "human_review", human_review_required: true, automatic_execution: false },
    { task_id: "task-demo-4", status: "waiting_external", priority: "low", source_kind: "shadow_wait", ticker: null, title: "Wait for the next market session", detail: "The paper portfolio cannot fill on its issue date.", capability: "system_wait", human_review_required: true, automatic_execution: false },
  ],
  sources: [],
  audit: { blocking_checks_passed: true },
  manifest: { artifact_sha256: {} },
  tasks_executed: 0,
  automatic_execution: null,
  orders_sent: 0,
  investment_ready: false,
  live_trading: false,
};
