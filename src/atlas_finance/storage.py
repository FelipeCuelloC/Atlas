from __future__ import annotations

import json
import tempfile
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import duckdb
import polars as pl

if TYPE_CHECKING:
    from atlas_finance.connectors.sec import (
        CompanyBundle,
        CompanyProfile,
        FundamentalFact,
        RecentFiling,
    )
    from atlas_finance.documents import DocumentEvidencePackage, EvidenceFragment
    from atlas_finance.financial_normalizer import FinancialNormalizationPackage
    from atlas_finance.monitoring import ResearchAlert
    from atlas_finance.valuation import ScenarioValuation

CONNECT_RETRY_SECONDS = 20.0


class Warehouse:
    def __init__(
        self,
        path: Path,
        *,
        read_only: bool = False,
        observed_before: datetime | None = None,
    ) -> None:
        self.path = path
        self.read_only = read_only
        self.observed_before = observed_before
        if not read_only:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> duckdb.DuckDBPyConnection:
        # DuckDB allows one writing process per file. The terminal, the nightly tasks and a
        # job launched by hand overlap for moments, so wait briefly instead of failing a run.
        deadline = time.monotonic() + CONNECT_RETRY_SECONDS
        while True:
            try:
                return duckdb.connect(str(self.path), read_only=self.read_only)
            except duckdb.IOException:
                if not self.path.is_file() or time.monotonic() >= deadline:
                    raise
                time.sleep(0.25)

    def initialize(self) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS market_prices (
                    symbol VARCHAR NOT NULL,
                    date DATE NOT NULL,
                    open DOUBLE NOT NULL,
                    high DOUBLE NOT NULL,
                    low DOUBLE NOT NULL,
                    close DOUBLE NOT NULL,
                    volume BIGINT NOT NULL,
                    source VARCHAR NOT NULL,
                    ingested_at TIMESTAMP NOT NULL,
                    PRIMARY KEY (symbol, date, source)
                );

                CREATE TABLE IF NOT EXISTS market_prices_eod (
                    symbol VARCHAR NOT NULL,
                    date DATE NOT NULL,
                    open DOUBLE NOT NULL,
                    high DOUBLE NOT NULL,
                    low DOUBLE NOT NULL,
                    close DOUBLE NOT NULL,
                    adjusted_close DOUBLE,
                    volume BIGINT NOT NULL,
                    dividend_amount DOUBLE,
                    split_coefficient DOUBLE,
                    currency VARCHAR NOT NULL,
                    price_basis VARCHAR NOT NULL,
                    provider VARCHAR NOT NULL,
                    source VARCHAR NOT NULL,
                    source_url VARCHAR NOT NULL,
                    source_hash VARCHAR NOT NULL,
                    observed_at TIMESTAMP NOT NULL,
                    availability_policy VARCHAR NOT NULL,
                    ingested_at TIMESTAMP NOT NULL,
                    PRIMARY KEY (symbol, date, provider, price_basis, source_hash)
                );

                CREATE OR REPLACE VIEW market_prices_eod_latest AS
                SELECT *
                FROM market_prices_eod
                QUALIFY row_number() OVER (
                    PARTITION BY symbol, date, provider, price_basis
                    ORDER BY observed_at DESC, ingested_at DESC, source_hash DESC
                ) = 1;

                CREATE TABLE IF NOT EXISTS market_data_updates (
                    run_id VARCHAR PRIMARY KEY,
                    symbol VARCHAR NOT NULL,
                    generated_at TIMESTAMP NOT NULL,
                    summary_json JSON NOT NULL,
                    artifact_dir VARCHAR NOT NULL,
                    source_hash VARCHAR NOT NULL
                );

                CREATE TABLE IF NOT EXISTS research_runs (
                    run_id VARCHAR PRIMARY KEY,
                    started_at TIMESTAMP NOT NULL,
                    status VARCHAR NOT NULL,
                    data_hash VARCHAR NOT NULL,
                    parameters_json JSON NOT NULL,
                    quality_json JSON NOT NULL,
                    summary_json JSON NOT NULL,
                    artifact_dir VARCHAR NOT NULL
                );

                CREATE TABLE IF NOT EXISTS strategy_signals (
                    run_id VARCHAR NOT NULL,
                    date DATE NOT NULL,
                    symbol VARCHAR NOT NULL,
                    close DOUBLE NOT NULL,
                    asset_return DOUBLE,
                    momentum DOUBLE,
                    signal DOUBLE,
                    rank DOUBLE,
                    weight DOUBLE NOT NULL,
                    previous_weight DOUBLE NOT NULL,
                    weight_delta DOUBLE NOT NULL
                );

                CREATE TABLE IF NOT EXISTS equity_curve (
                    run_id VARCHAR NOT NULL,
                    date DATE NOT NULL,
                    gross_return DOUBLE NOT NULL,
                    turnover DOUBLE NOT NULL,
                    cost DOUBLE NOT NULL,
                    net_return DOUBLE NOT NULL,
                    equity DOUBLE NOT NULL
                );

                CREATE TABLE IF NOT EXISTS companies (
                    cik BIGINT PRIMARY KEY,
                    name VARCHAR NOT NULL,
                    ticker VARCHAR NOT NULL,
                    exchange VARCHAR NOT NULL,
                    entity_type VARCHAR NOT NULL,
                    sic VARCHAR NOT NULL,
                    sic_description VARCHAR NOT NULL,
                    fiscal_year_end VARCHAR NOT NULL,
                    state_of_incorporation VARCHAR NOT NULL,
                    category VARCHAR NOT NULL,
                    source_url VARCHAR NOT NULL,
                    source_hash VARCHAR NOT NULL,
                    observed_at TIMESTAMP NOT NULL,
                    updated_at TIMESTAMP NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sec_filings (
                    cik BIGINT NOT NULL,
                    accession_number VARCHAR NOT NULL,
                    filing_date DATE NOT NULL,
                    report_date DATE,
                    acceptance_datetime VARCHAR,
                    form VARCHAR NOT NULL,
                    primary_document VARCHAR,
                    description VARCHAR,
                    document_url VARCHAR,
                    source_url VARCHAR NOT NULL,
                    source_hash VARCHAR NOT NULL,
                    observed_at TIMESTAMP NOT NULL,
                    PRIMARY KEY (cik, accession_number)
                );

                CREATE TABLE IF NOT EXISTS company_facts (
                    fact_id VARCHAR PRIMARY KEY,
                    cik BIGINT NOT NULL,
                    ticker VARCHAR NOT NULL,
                    metric VARCHAR NOT NULL,
                    label VARCHAR NOT NULL,
                    taxonomy VARCHAR NOT NULL,
                    tag VARCHAR NOT NULL,
                    unit VARCHAR NOT NULL,
                    start_date DATE,
                    end_date DATE NOT NULL,
                    filed_date DATE NOT NULL,
                    accession_number VARCHAR NOT NULL,
                    form VARCHAR NOT NULL,
                    fiscal_year INTEGER,
                    fiscal_period VARCHAR,
                    frame VARCHAR,
                    value DOUBLE NOT NULL,
                    source_url VARCHAR NOT NULL,
                    source_hash VARCHAR NOT NULL,
                    observed_at TIMESTAMP NOT NULL
                );

                CREATE TABLE IF NOT EXISTS company_dossiers (
                    run_id VARCHAR PRIMARY KEY,
                    ticker VARCHAR NOT NULL,
                    cik BIGINT NOT NULL,
                    generated_at TIMESTAMP NOT NULL,
                    summary_json JSON NOT NULL,
                    artifact_dir VARCHAR NOT NULL,
                    source_hashes_json JSON NOT NULL
                );

                CREATE TABLE IF NOT EXISTS normalized_financials (
                    run_id VARCHAR NOT NULL,
                    row_id VARCHAR NOT NULL,
                    entity VARCHAR NOT NULL,
                    ticker VARCHAR NOT NULL,
                    cik BIGINT NOT NULL,
                    source_id VARCHAR NOT NULL,
                    statement VARCHAR NOT NULL,
                    line_item_original VARCHAR NOT NULL,
                    line_item_standard VARCHAR NOT NULL,
                    line_item_id VARCHAR NOT NULL,
                    period_end DATE NOT NULL,
                    period_label VARCHAR NOT NULL,
                    period_type VARCHAR NOT NULL,
                    currency VARCHAR NOT NULL,
                    units VARCHAR NOT NULL,
                    source_value VARCHAR NOT NULL,
                    normalized_value DOUBLE NOT NULL,
                    normalization_method VARCHAR NOT NULL,
                    source_location VARCHAR NOT NULL,
                    evidence_label VARCHAR NOT NULL,
                    confidence VARCHAR NOT NULL,
                    comparison_status VARCHAR NOT NULL,
                    filed_date DATE NOT NULL,
                    observed_at TIMESTAMP NOT NULL,
                    source_hash VARCHAR NOT NULL,
                    normalization_note VARCHAR NOT NULL,
                    PRIMARY KEY (run_id, row_id)
                );

                CREATE TABLE IF NOT EXISTS financial_ratios (
                    run_id VARCHAR NOT NULL,
                    row_id VARCHAR NOT NULL,
                    entity VARCHAR NOT NULL,
                    ticker VARCHAR NOT NULL,
                    cik BIGINT NOT NULL,
                    ratio_name VARCHAR NOT NULL,
                    ratio_id VARCHAR NOT NULL,
                    period_end DATE NOT NULL,
                    period_label VARCHAR NOT NULL,
                    period_type VARCHAR NOT NULL,
                    units VARCHAR NOT NULL,
                    value DOUBLE NOT NULL,
                    formula VARCHAR NOT NULL,
                    input_row_ids VARCHAR NOT NULL,
                    source_ids VARCHAR NOT NULL,
                    evidence_label VARCHAR NOT NULL,
                    confidence VARCHAR NOT NULL,
                    calculation_note VARCHAR NOT NULL,
                    PRIMARY KEY (run_id, row_id)
                );

                CREATE TABLE IF NOT EXISTS financial_normalization_runs (
                    run_id VARCHAR PRIMARY KEY,
                    ticker VARCHAR NOT NULL,
                    cik BIGINT NOT NULL,
                    as_of_date DATE NOT NULL,
                    generated_at TIMESTAMP NOT NULL,
                    readiness VARCHAR NOT NULL,
                    summary_json JSON NOT NULL,
                    artifact_dir VARCHAR NOT NULL
                );

                CREATE TABLE IF NOT EXISTS filing_documents (
                    document_id VARCHAR PRIMARY KEY,
                    ticker VARCHAR NOT NULL,
                    cik BIGINT NOT NULL,
                    accession_number VARCHAR NOT NULL,
                    form VARCHAR NOT NULL,
                    filing_date DATE NOT NULL,
                    report_date DATE,
                    document_url VARCHAR NOT NULL,
                    source_hash VARCHAR NOT NULL,
                    observed_at TIMESTAMP NOT NULL,
                    cache_hit BOOLEAN NOT NULL,
                    local_snapshot VARCHAR NOT NULL,
                    characters BIGINT NOT NULL,
                    fragments BIGINT NOT NULL,
                    truncated BOOLEAN NOT NULL,
                    ingested_at TIMESTAMP NOT NULL
                );

                CREATE TABLE IF NOT EXISTS document_fragments (
                    fragment_id VARCHAR PRIMARY KEY,
                    document_id VARCHAR NOT NULL,
                    ticker VARCHAR NOT NULL,
                    cik BIGINT NOT NULL,
                    accession_number VARCHAR NOT NULL,
                    form VARCHAR NOT NULL,
                    filing_date DATE NOT NULL,
                    report_date DATE,
                    document_url VARCHAR NOT NULL,
                    source_hash VARCHAR NOT NULL,
                    observed_at TIMESTAMP NOT NULL,
                    section VARCHAR NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    char_start BIGINT NOT NULL,
                    char_end BIGINT NOT NULL,
                    text VARCHAR NOT NULL,
                    evidence_label VARCHAR NOT NULL,
                    confidence VARCHAR NOT NULL,
                    ingested_at TIMESTAMP NOT NULL
                );

                CREATE TABLE IF NOT EXISTS company_research (
                    run_id VARCHAR PRIMARY KEY,
                    ticker VARCHAR NOT NULL,
                    cik BIGINT NOT NULL,
                    as_of_date DATE NOT NULL,
                    generated_at TIMESTAMP NOT NULL,
                    summary_json JSON NOT NULL,
                    artifact_dir VARCHAR NOT NULL
                );

                CREATE TABLE IF NOT EXISTS thesis_versions (
                    ticker VARCHAR NOT NULL,
                    thesis_id VARCHAR NOT NULL,
                    version INTEGER NOT NULL,
                    as_of_date DATE NOT NULL,
                    created_at TIMESTAMP NOT NULL,
                    status VARCHAR NOT NULL,
                    thesis_json JSON NOT NULL,
                    artifact_dir VARCHAR NOT NULL,
                    research_run_id VARCHAR NOT NULL,
                    PRIMARY KEY (ticker, version)
                );

                CREATE TABLE IF NOT EXISTS daily_runs (
                    run_id VARCHAR PRIMARY KEY,
                    generated_at TIMESTAMP NOT NULL,
                    mode VARCHAR NOT NULL,
                    watchlist_json JSON NOT NULL,
                    summary_json JSON NOT NULL,
                    artifact_dir VARCHAR NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scenario_valuations (
                    research_run_id VARCHAR NOT NULL,
                    valuation_id VARCHAR NOT NULL,
                    ticker VARCHAR NOT NULL,
                    as_of_date DATE NOT NULL,
                    scenario_id VARCHAR NOT NULL,
                    scenario_name VARCHAR NOT NULL,
                    input_period VARCHAR NOT NULL,
                    input_eps DOUBLE NOT NULL,
                    eps_growth_pct DOUBLE NOT NULL,
                    exit_pe DOUBLE NOT NULL,
                    discount_rate_pct DOUBLE NOT NULL,
                    horizon_years INTEGER NOT NULL,
                    future_eps DOUBLE NOT NULL,
                    future_scenario_price DOUBLE NOT NULL,
                    present_value_per_share DOUBLE NOT NULL,
                    formula VARCHAR NOT NULL,
                    input_row_ids VARCHAR NOT NULL,
                    source_ids VARCHAR NOT NULL,
                    evidence_label VARCHAR NOT NULL,
                    confidence VARCHAR NOT NULL,
                    PRIMARY KEY (research_run_id, valuation_id)
                );

                CREATE TABLE IF NOT EXISTS research_alerts (
                    research_run_id VARCHAR NOT NULL,
                    alert_id VARCHAR NOT NULL,
                    ticker VARCHAR NOT NULL,
                    as_of_date DATE NOT NULL,
                    alert_type VARCHAR NOT NULL,
                    severity VARCHAR NOT NULL,
                    title VARCHAR NOT NULL,
                    explanation VARCHAR NOT NULL,
                    current_value DOUBLE,
                    previous_value DOUBLE,
                    delta DOUBLE,
                    units VARCHAR,
                    current_period VARCHAR,
                    previous_period VARCHAR,
                    source_ids VARCHAR NOT NULL,
                    evidence_label VARCHAR NOT NULL,
                    status VARCHAR NOT NULL,
                    PRIMARY KEY (research_run_id, alert_id)
                );
                """
            )

    def write_prices(self, prices: pl.DataFrame) -> None:
        with tempfile.TemporaryDirectory(prefix="atlas-stage-", dir=self.path.parent) as stage:
            prices_path = Path(stage) / "prices.parquet"
            prices.write_parquet(prices_path)
            with self.connect() as connection:
                connection.execute(
                    """
                    INSERT OR REPLACE INTO market_prices
                    SELECT symbol, date, open, high, low, close, volume, source, CURRENT_TIMESTAMP
                    FROM read_parquet(?)
                    """,
                    [str(prices_path)],
                )

    def write_market_prices_eod(self, prices: pl.DataFrame) -> None:
        with tempfile.TemporaryDirectory(
            prefix="atlas-market-stage-", dir=self.path.parent
        ) as stage:
            prices_path = Path(stage) / "market-prices.parquet"
            prices.write_parquet(prices_path)
            with self.connect() as connection:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO market_prices_eod
                    SELECT
                        symbol, CAST(date AS DATE), open, high, low, close, adjusted_close,
                        volume, dividend_amount, split_coefficient, currency, price_basis,
                        provider, source, source_url, source_hash,
                        CAST(observed_at AS TIMESTAMP), availability_policy, CURRENT_TIMESTAMP
                    FROM read_parquet(?)
                    """,
                    [str(prices_path)],
                )

    def record_market_update(
        self,
        *,
        run_id: str,
        symbol: str,
        generated_at: str,
        summary: dict[str, object],
        artifact_dir: str,
        source_hash: str,
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO market_data_updates
                VALUES (?, ?, CAST(? AS TIMESTAMP), ?, ?, ?)
                """,
                [
                    run_id,
                    symbol,
                    generated_at,
                    json.dumps(summary, sort_keys=True),
                    artifact_dir,
                    source_hash,
                ],
            )

    def record_run(
        self,
        *,
        run_id: str,
        started_at: str,
        data_hash: str,
        parameters: dict[str, object],
        quality: dict[str, object],
        summary: dict[str, object],
        artifact_dir: str,
        signals: pl.DataFrame,
        equity: pl.DataFrame,
    ) -> None:
        signal_rows = signals.with_columns(pl.lit(run_id).alias("run_id")).select(
            "run_id", *signals.columns
        )
        equity_rows = equity.with_columns(pl.lit(run_id).alias("run_id")).select(
            "run_id", *equity.columns
        )
        with tempfile.TemporaryDirectory(prefix="atlas-stage-", dir=self.path.parent) as stage:
            signals_path = Path(stage) / "signals.parquet"
            equity_path = Path(stage) / "equity.parquet"
            signal_rows.write_parquet(signals_path)
            equity_rows.write_parquet(equity_path)
            with self.connect() as connection:
                connection.execute("BEGIN TRANSACTION")
                try:
                    connection.execute(
                        """
                        INSERT INTO research_runs
                        VALUES (?, CAST(? AS TIMESTAMP), 'success', ?, ?, ?, ?, ?)
                        """,
                        [
                            run_id,
                            started_at,
                            data_hash,
                            json.dumps(parameters, sort_keys=True),
                            json.dumps(quality, sort_keys=True),
                            json.dumps(summary, sort_keys=True),
                            artifact_dir,
                        ],
                    )
                    connection.execute(
                        "INSERT INTO strategy_signals SELECT * FROM read_parquet(?)",
                        [str(signals_path)],
                    )
                    connection.execute(
                        "INSERT INTO equity_curve SELECT * FROM read_parquet(?)",
                        [str(equity_path)],
                    )
                    connection.execute("COMMIT")
                except Exception:
                    connection.execute("ROLLBACK")
                    raise

    def write_company_bundle(self, bundle: CompanyBundle) -> None:
        filing_records = [asdict(item) for item in bundle.filings]
        fact_records = [asdict(item) for item in bundle.facts]
        with tempfile.TemporaryDirectory(prefix="atlas-stage-", dir=self.path.parent) as stage:
            stage_path = Path(stage)
            filings_path = stage_path / "filings.parquet"
            facts_path = stage_path / "facts.parquet"
            if filing_records:
                pl.DataFrame(filing_records, strict=False, infer_schema_length=None).write_parquet(
                    filings_path
                )
            if fact_records:
                pl.DataFrame(fact_records, strict=False, infer_schema_length=None).write_parquet(
                    facts_path
                )

            profile = bundle.profile
            with self.connect() as connection:
                connection.execute("BEGIN TRANSACTION")
                try:
                    connection.execute(
                        """
                        INSERT OR REPLACE INTO companies
                        VALUES (
                            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMP),
                            CURRENT_TIMESTAMP
                        )
                        """,
                        [
                            profile.cik,
                            profile.name,
                            profile.ticker,
                            profile.exchange,
                            profile.entity_type,
                            profile.sic,
                            profile.sic_description,
                            profile.fiscal_year_end,
                            profile.state_of_incorporation,
                            profile.category,
                            profile.source_url,
                            profile.source_hash,
                            profile.observed_at,
                        ],
                    )
                    if filing_records:
                        connection.execute(
                            """
                            INSERT OR REPLACE INTO sec_filings
                            SELECT
                                cik, accession_number, CAST(filing_date AS DATE),
                                TRY_CAST(report_date AS DATE), acceptance_datetime, form,
                                primary_document, description, document_url, source_url,
                                source_hash, CAST(observed_at AS TIMESTAMP)
                            FROM read_parquet(?)
                            """,
                            [str(filings_path)],
                        )
                    if fact_records:
                        connection.execute(
                            """
                            INSERT OR REPLACE INTO company_facts
                            SELECT
                                fact_id, cik, ticker, metric, label, taxonomy, tag, unit,
                                TRY_CAST(start_date AS DATE), CAST(end_date AS DATE),
                                CAST(filed_date AS DATE), accession_number, form,
                                fiscal_year, fiscal_period, frame, value, source_url,
                                source_hash, CAST(observed_at AS TIMESTAMP)
                            FROM read_parquet(?)
                            """,
                            [str(facts_path)],
                        )
                    connection.execute("COMMIT")
                except Exception:
                    connection.execute("ROLLBACK")
                    raise

    def record_company_dossier(
        self,
        *,
        run_id: str,
        ticker: str,
        cik: int,
        generated_at: str,
        summary: dict[str, object],
        artifact_dir: str,
        source_hashes: list[str],
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO company_dossiers
                VALUES (?, ?, ?, CAST(? AS TIMESTAMP), ?, ?, ?)
                """,
                [
                    run_id,
                    ticker,
                    cik,
                    generated_at,
                    json.dumps(summary, sort_keys=True),
                    artifact_dir,
                    json.dumps(source_hashes),
                ],
            )

    def load_company(self, ticker: str) -> CompanyProfile | None:
        from atlas_finance.connectors.sec import CompanyProfile

        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT cik, name, ticker, exchange, entity_type, sic, sic_description,
                       fiscal_year_end, state_of_incorporation, category, source_url,
                       source_hash, observed_at
                FROM companies
                WHERE upper(ticker) = upper(?)
                ORDER BY updated_at DESC
                LIMIT 1
                """,
                [ticker],
            ).fetchone()
        if row is None:
            return None
        return CompanyProfile(
            cik=int(row[0]),
            name=row[1],
            ticker=row[2],
            exchange=row[3],
            entity_type=row[4],
            sic=row[5],
            sic_description=row[6],
            fiscal_year_end=row[7],
            state_of_incorporation=row[8],
            category=row[9],
            source_url=row[10],
            source_hash=row[11],
            observed_at=row[12].isoformat(),
        )

    def load_company_facts(self, ticker: str) -> tuple[FundamentalFact, ...]:
        from atlas_finance.connectors.sec import FundamentalFact

        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT fact_id, cik, ticker, metric, label, taxonomy, tag, unit,
                       start_date, end_date, filed_date, accession_number, form,
                       fiscal_year, fiscal_period, frame, value, source_url,
                       source_hash, observed_at
                FROM company_facts
                WHERE upper(ticker) = upper(?)
                ORDER BY end_date, filed_date, fact_id
                """,
                [ticker],
            ).fetchall()
        return tuple(
            FundamentalFact(
                fact_id=row[0],
                cik=int(row[1]),
                ticker=row[2],
                metric=row[3],
                label=row[4],
                taxonomy=row[5],
                tag=row[6],
                unit=row[7],
                start_date=row[8].isoformat() if row[8] is not None else None,
                end_date=row[9].isoformat(),
                filed_date=row[10].isoformat(),
                accession_number=row[11],
                form=row[12],
                fiscal_year=row[13],
                fiscal_period=row[14],
                frame=row[15],
                value=float(row[16]),
                source_url=row[17],
                source_hash=row[18],
                observed_at=row[19].isoformat(),
            )
            for row in rows
        )

    def load_company_filings(self, ticker: str) -> tuple[RecentFiling, ...]:
        from atlas_finance.connectors.sec import RecentFiling

        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT filing.cik, filing.accession_number, filing.filing_date,
                       filing.report_date, filing.acceptance_datetime, filing.form,
                       filing.primary_document, filing.description, filing.document_url,
                       filing.source_url, filing.source_hash, filing.observed_at
                FROM sec_filings AS filing
                JOIN companies AS company USING (cik)
                WHERE upper(company.ticker) = upper(?)
                ORDER BY filing.filing_date DESC, filing.accession_number DESC
                """,
                [ticker],
            ).fetchall()
        return tuple(
            RecentFiling(
                cik=int(row[0]),
                accession_number=row[1],
                filing_date=row[2].isoformat(),
                report_date=row[3].isoformat() if row[3] is not None else None,
                acceptance_datetime=row[4],
                form=row[5],
                primary_document=row[6],
                description=row[7],
                document_url=row[8],
                source_url=row[9],
                source_hash=row[10],
                observed_at=row[11].isoformat(),
            )
            for row in rows
        )

    def load_market_prices(self, ticker: str, *, as_of: str) -> pl.DataFrame:
        with self.connect() as connection:
            result = connection.execute(
                """
                SELECT symbol, date, open, high, low, close, adjusted_close, volume,
                       dividend_amount, split_coefficient, currency, price_basis,
                       provider, source, source_url, source_hash, observed_at,
                       availability_policy
                FROM (
                    SELECT * FROM market_prices_eod
                    WHERE observed_at <= COALESCE(CAST(? AS TIMESTAMP), TIMESTAMP '9999-12-31')
                    QUALIFY row_number() OVER (
                        PARTITION BY symbol, date, provider, price_basis
                        ORDER BY observed_at DESC, ingested_at DESC, source_hash DESC
                    ) = 1
                )
                WHERE upper(symbol) = upper(?) AND date <= CAST(? AS DATE)
                QUALIFY row_number() OVER (
                    PARTITION BY symbol, date
                    ORDER BY
                        CASE WHEN adjusted_close IS NOT NULL
                                  AND dividend_amount IS NOT NULL
                                  AND split_coefficient IS NOT NULL
                             THEN 0 ELSE 1 END,
                        observed_at DESC,
                        ingested_at DESC
                ) = 1
                ORDER BY date
                """,
                [
                    self.observed_before.astimezone(UTC).replace(tzinfo=None)
                    if self.observed_before
                    else None,
                    ticker,
                    as_of,
                ],
            )
            columns = [description[0] for description in result.description]
            rows = result.fetchall()
        return pl.DataFrame(rows, schema=columns, orient="row")

    def write_document_evidence(self, package: DocumentEvidencePackage) -> None:
        if not package.documents:
            return
        document_records = [asdict(document) for document in package.documents]
        fragment_records = [asdict(fragment) for fragment in package.fragments]
        with tempfile.TemporaryDirectory(
            prefix="atlas-documents-stage-", dir=self.path.parent
        ) as stage:
            document_path = Path(stage) / "documents.parquet"
            fragment_path = Path(stage) / "fragments.parquet"
            pl.DataFrame(document_records, strict=False, infer_schema_length=None).write_parquet(
                document_path
            )
            if fragment_records:
                pl.DataFrame(
                    fragment_records, strict=False, infer_schema_length=None
                ).write_parquet(fragment_path)
            with self.connect() as connection:
                connection.execute("BEGIN TRANSACTION")
                try:
                    connection.execute(
                        """
                        INSERT OR REPLACE INTO filing_documents
                        SELECT
                            document_id, ticker, cik, accession_number, form,
                            CAST(filing_date AS DATE), TRY_CAST(report_date AS DATE),
                            document_url, source_hash, CAST(observed_at AS TIMESTAMP),
                            cache_hit, local_snapshot, characters, fragments, truncated,
                            CURRENT_TIMESTAMP
                        FROM read_parquet(?)
                        """,
                        [str(document_path)],
                    )
                    if fragment_records:
                        connection.execute(
                            """
                            INSERT OR REPLACE INTO document_fragments
                            SELECT
                                fragment_id, document_id, ticker, cik, accession_number,
                                form, CAST(filing_date AS DATE), TRY_CAST(report_date AS DATE),
                                document_url, source_hash, CAST(observed_at AS TIMESTAMP),
                                section, chunk_index, char_start, char_end, text,
                                evidence_label, confidence, CURRENT_TIMESTAMP
                            FROM read_parquet(?)
                            """,
                            [str(fragment_path)],
                        )
                    connection.execute("COMMIT")
                except Exception:
                    connection.execute("ROLLBACK")
                    raise

    def record_company_research(
        self,
        *,
        run_id: str,
        ticker: str,
        cik: int,
        as_of: str,
        generated_at: str,
        summary: dict[str, object],
        artifact_dir: str,
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO company_research
                VALUES (?, ?, ?, CAST(? AS DATE), CAST(? AS TIMESTAMP), ?, ?)
                """,
                [
                    run_id,
                    ticker,
                    cik,
                    as_of,
                    generated_at,
                    json.dumps(summary, sort_keys=True),
                    artifact_dir,
                ],
            )

    def latest_thesis(self, ticker: str, *, as_of: str | None = None) -> dict[str, object] | None:
        date_filter = "AND as_of_date <= CAST(? AS DATE)" if as_of is not None else ""
        parameters = [ticker, as_of] if as_of is not None else [ticker]
        with self.connect() as connection:
            row = connection.execute(
                f"""
                SELECT thesis_json
                FROM thesis_versions
                WHERE upper(ticker) = upper(?)
                {date_filter}
                ORDER BY version DESC
                LIMIT 1
                """,
                parameters,
            ).fetchone()
        return json.loads(row[0]) if row is not None else None

    def latest_theses(self, *, as_of: str | None = None) -> list[dict[str, object]]:
        date_filter = "WHERE as_of_date <= CAST(? AS DATE)" if as_of is not None else ""
        parameters = [as_of] if as_of is not None else []
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT thesis_json
                FROM thesis_versions
                {date_filter}
                QUALIFY row_number() OVER (
                    PARTITION BY upper(ticker)
                    ORDER BY version DESC
                ) = 1
                ORDER BY upper(ticker)
                """,
                parameters,
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def record_thesis_version(
        self,
        *,
        thesis: dict[str, object],
        created_at: str,
        artifact_dir: str,
        research_run_id: str,
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO thesis_versions
                VALUES (?, ?, ?, CAST(? AS DATE), CAST(? AS TIMESTAMP), ?, ?, ?, ?)
                """,
                [
                    thesis["ticker"],
                    thesis["thesis_id"],
                    thesis["version"],
                    thesis["as_of"],
                    created_at,
                    thesis["status"],
                    json.dumps(thesis, sort_keys=True),
                    artifact_dir,
                    research_run_id,
                ],
            )

    def record_research_analysis(
        self,
        *,
        research_run_id: str,
        valuations: tuple[ScenarioValuation, ...],
        alerts: tuple[ResearchAlert, ...],
    ) -> None:
        with self.connect() as connection:
            connection.execute("BEGIN TRANSACTION")
            try:
                for valuation in valuations:
                    connection.execute(
                        """
                        INSERT INTO scenario_valuations VALUES (
                            ?, ?, ?, CAST(? AS DATE), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                            ?, ?, ?, ?, ?
                        )
                        """,
                        [research_run_id, *asdict(valuation).values()],
                    )
                for alert in alerts:
                    connection.execute(
                        """
                        INSERT INTO research_alerts VALUES (
                            ?, ?, ?, CAST(? AS DATE), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                        )
                        """,
                        [research_run_id, *asdict(alert).values()],
                    )
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise

    def latest_research_alerts(self, ticker: str, *, limit: int = 20) -> list[dict[str, object]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT alert_id, alert_type, severity, title, explanation, as_of_date,
                       source_ids, evidence_label, status
                FROM research_alerts
                WHERE upper(ticker) = upper(?)
                  AND research_run_id = (
                      SELECT run_id
                      FROM company_research
                      WHERE upper(ticker) = upper(?)
                      ORDER BY generated_at DESC
                      LIMIT 1
                  )
                ORDER BY CASE severity WHEN 'high' THEN 0 ELSE 1 END, alert_type, alert_id
                LIMIT ?
                """,
                [ticker, ticker, limit],
            ).fetchall()
        return [
            {
                "alert_id": row[0],
                "alert_type": row[1],
                "severity": row[2],
                "title": row[3],
                "explanation": row[4],
                "as_of": str(row[5]),
                "source_ids": row[6],
                "evidence_label": row[7],
                "status": row[8],
            }
            for row in rows
        ]

    def load_document_fragments(self, ticker: str, limit: int = 12) -> tuple[EvidenceFragment, ...]:
        from atlas_finance.documents import EvidenceFragment

        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT fragment_id, document_id, ticker, cik, accession_number, form,
                       filing_date, report_date, document_url, source_hash, observed_at,
                       section, chunk_index, char_start, char_end, text, evidence_label,
                       confidence
                FROM document_fragments
                WHERE upper(ticker) = upper(?)
                ORDER BY filing_date DESC, form, chunk_index
                LIMIT ?
                """,
                [ticker, limit],
            ).fetchall()
        return tuple(
            EvidenceFragment(
                fragment_id=row[0],
                document_id=row[1],
                ticker=row[2],
                cik=int(row[3]),
                accession_number=row[4],
                form=row[5],
                filing_date=row[6].isoformat(),
                report_date=row[7].isoformat() if row[7] is not None else "",
                document_url=row[8],
                source_hash=row[9],
                observed_at=row[10].isoformat(),
                section=row[11],
                chunk_index=int(row[12]),
                char_start=int(row[13]),
                char_end=int(row[14]),
                text=row[15],
                evidence_label=row[16],
                confidence=row[17],
            )
            for row in rows
        )

    def record_daily_run(
        self,
        *,
        run_id: str,
        generated_at: str,
        mode: str,
        watchlist: list[str],
        summary: dict[str, object],
        artifact_dir: str,
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO daily_runs
                VALUES (?, CAST(? AS TIMESTAMP), ?, ?, ?, ?)
                """,
                [
                    run_id,
                    generated_at,
                    mode,
                    json.dumps(watchlist),
                    json.dumps(summary, sort_keys=True),
                    artifact_dir,
                ],
            )

    def write_financial_normalization(
        self,
        *,
        run_id: str,
        generated_at: str,
        package: FinancialNormalizationPackage,
        summary: dict[str, object],
        artifact_dir: str,
    ) -> None:
        records = [{"run_id": run_id, **asdict(row)} for row in package.rows]
        ratio_records = [{"run_id": run_id, **asdict(row)} for row in package.ratios]
        with tempfile.TemporaryDirectory(
            prefix="atlas-financials-stage-", dir=self.path.parent
        ) as stage:
            rows_path = Path(stage) / "normalized-financials.parquet"
            pl.DataFrame(records, strict=False, infer_schema_length=None).write_parquet(rows_path)
            ratios_path = Path(stage) / "financial-ratios.parquet"
            if ratio_records:
                pl.DataFrame(ratio_records, strict=False, infer_schema_length=None).write_parquet(
                    ratios_path
                )
            first = package.rows[0]
            with self.connect() as connection:
                connection.execute("BEGIN TRANSACTION")
                try:
                    connection.execute(
                        """
                        INSERT INTO financial_normalization_runs
                        VALUES (
                            ?, ?, ?, CAST(? AS DATE), CAST(? AS TIMESTAMP), ?, ?, ?
                        )
                        """,
                        [
                            run_id,
                            first.ticker,
                            first.cik,
                            package.as_of,
                            generated_at,
                            package.readiness,
                            json.dumps(summary, sort_keys=True),
                            artifact_dir,
                        ],
                    )
                    connection.execute(
                        """
                        INSERT INTO normalized_financials
                        SELECT
                            run_id, row_id, entity, ticker, cik, source_id, statement,
                            line_item_original, line_item_standard, line_item_id,
                            CAST(period_end AS DATE), period_label, period_type, currency,
                            units, source_value, normalized_value, normalization_method,
                            source_location, evidence_label, confidence, comparison_status,
                            CAST(filed_date AS DATE), CAST(observed_at AS TIMESTAMP),
                            source_hash, normalization_note
                        FROM read_parquet(?)
                        """,
                        [str(rows_path)],
                    )
                    if ratio_records:
                        connection.execute(
                            """
                            INSERT INTO financial_ratios
                            SELECT
                                run_id, row_id, entity, ticker, cik, ratio_name, ratio_id,
                                CAST(period_end AS DATE), period_label, period_type, units,
                                value, formula, input_row_ids, source_ids, evidence_label,
                                confidence, calculation_note
                            FROM read_parquet(?)
                            """,
                            [str(ratios_path)],
                        )
                    connection.execute("COMMIT")
                except Exception:
                    connection.execute("ROLLBACK")
                    raise

    def latest_runs(self, limit: int = 5) -> list[dict[str, object]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT run_id, started_at, status, summary_json, artifact_dir
                FROM research_runs
                ORDER BY started_at DESC
                LIMIT ?
                """,
                [limit],
            ).fetchall()
        return [
            {
                "run_id": row[0],
                "started_at": str(row[1]),
                "status": row[2],
                "summary": json.loads(row[3]),
                "artifact_dir": row[4],
            }
            for row in rows
        ]

    def latest_company_dossiers(self, limit: int = 5) -> list[dict[str, object]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT run_id, ticker, cik, generated_at, summary_json, artifact_dir,
                       source_hashes_json
                FROM company_dossiers
                ORDER BY generated_at DESC
                LIMIT ?
                """,
                [limit],
            ).fetchall()
        return [
            {
                "run_id": row[0],
                "ticker": row[1],
                "cik": row[2],
                "generated_at": str(row[3]),
                "summary": json.loads(row[4]),
                "artifact_dir": row[5],
                "source_hashes": json.loads(row[6]),
            }
            for row in rows
        ]

    def latest_market_updates(self, limit: int = 5) -> list[dict[str, object]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT run_id, symbol, generated_at, summary_json, artifact_dir, source_hash
                FROM market_data_updates
                ORDER BY generated_at DESC
                LIMIT ?
                """,
                [limit],
            ).fetchall()
        return [
            {
                "run_id": row[0],
                "symbol": row[1],
                "generated_at": str(row[2]),
                "summary": json.loads(row[3]),
                "artifact_dir": row[4],
                "source_hash": row[5],
            }
            for row in rows
        ]

    def latest_financial_normalizations(self, limit: int = 5) -> list[dict[str, object]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT run_id, ticker, cik, as_of_date, generated_at, readiness,
                       summary_json, artifact_dir
                FROM financial_normalization_runs
                ORDER BY generated_at DESC
                LIMIT ?
                """,
                [limit],
            ).fetchall()
        return [
            {
                "run_id": row[0],
                "ticker": row[1],
                "cik": row[2],
                "as_of": str(row[3]),
                "generated_at": str(row[4]),
                "readiness": row[5],
                "summary": json.loads(row[6]),
                "artifact_dir": row[7],
            }
            for row in rows
        ]

    def latest_company_research(self, limit: int = 5) -> list[dict[str, object]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT run_id, ticker, cik, as_of_date, generated_at, summary_json,
                       artifact_dir
                FROM company_research
                ORDER BY generated_at DESC
                LIMIT ?
                """,
                [limit],
            ).fetchall()
        return [
            {
                "run_id": row[0],
                "ticker": row[1],
                "cik": row[2],
                "as_of": str(row[3]),
                "generated_at": str(row[4]),
                "summary": json.loads(row[5]),
                "artifact_dir": row[6],
            }
            for row in rows
        ]

    def latest_company_research_for_ticker(self, ticker: str) -> dict[str, object] | None:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT run_id, ticker, cik, as_of_date, generated_at, summary_json,
                       artifact_dir
                FROM company_research
                WHERE upper(ticker) = upper(?)
                ORDER BY generated_at DESC
                LIMIT 1
                """,
                [ticker],
            ).fetchone()
        if row is None:
            return None
        return {
            "run_id": row[0],
            "ticker": row[1],
            "cik": row[2],
            "as_of": str(row[3]),
            "generated_at": str(row[4]),
            "summary": json.loads(row[5]),
            "artifact_dir": row[6],
        }
