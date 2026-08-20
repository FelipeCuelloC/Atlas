from __future__ import annotations

import json
import tempfile
from pathlib import Path

import duckdb
import polars as pl


class Warehouse:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(str(self.path))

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
