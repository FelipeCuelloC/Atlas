from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

import duckdb

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income.quality import validate

BOGOTA = timezone(timedelta(hours=-5))


def utc_stamp(value: datetime) -> str:
    if value.tzinfo is None:
        raise FixedIncomeError("La consulta requiere fecha con zona horaria")
    return value.astimezone(UTC).isoformat()


def normalized_hash(rows, events):
    payload = {
        "rows": sorted(rows, key=lambda r: (r[0], r[1])),
        "events": sorted(events, key=lambda e: e["event_id"]),
    }
    return sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


class FixedIncomeStore:
    """Own database only. No UPDATE/DELETE of batches, observations or receipts."""

    def __init__(self, runtime: Path):
        self.root = runtime / "fixed-income"
        self.db = self.root / "fixed_income.duckdb"

    @contextmanager
    def connect(self, readonly=False):
        if not readonly:
            self.root.mkdir(parents=True, exist_ok=True)
        try:
            with duckdb.connect(str(self.db), read_only=readonly) as con:
                if not readonly:
                    con.execute("""CREATE TABLE IF NOT EXISTS batches (
                        batch_id VARCHAR PRIMARY KEY, source_id VARCHAR, raw_sha256 VARCHAR,
                        source_url VARCHAR, parser VARCHAR, first_seen VARCHAR,
                        normalized_sha256 VARCHAR, published_at VARCHAR,
                        source_snapshot VARCHAR)""")
                    con.execute("""CREATE TABLE IF NOT EXISTS observations (
                        batch_id VARCHAR, series VARCHAR, observed_on DATE, value DOUBLE,
                        unit VARCHAR, PRIMARY KEY (batch_id, series, observed_on))""")
                    con.execute("""CREATE TABLE IF NOT EXISTS events (
                        batch_id VARCHAR, event_id VARCHAR, payload VARCHAR,
                        PRIMARY KEY (batch_id, event_id))""")
                    con.execute("""CREATE TABLE IF NOT EXISTS receipts (
                        receipt_id VARCHAR PRIMARY KEY, source_id VARCHAR, consulted_at VARCHAR,
                        status VARCHAR, batch_id VARCHAR, detail VARCHAR)""")
                yield con
        except duckdb.Error as exc:
            raise FixedIncomeError(
                f"Almacén TES no disponible; cerrar otro escritor: {exc}"
            ) from exc

    def record(
        self,
        source_id,
        raw,
        url,
        parser,
        rows,
        events,
        consulted_at,
        published_at=None,
        source_snapshot=None,
    ):
        stamp = utc_stamp(consulted_at)
        if urlsplit(url).scheme != "https" or not urlsplit(url).hostname or not raw:
            raise FixedIncomeError("Lote sin URL HTTPS o sin original")
        if rows:
            validate(rows, source_id, consulted_at.astimezone(BOGOTA).date())
        if not rows and not events:
            raise FixedIncomeError("Lote vacío; no se considera una carga exitosa")
        if published_at and datetime.fromisoformat(published_at) > consulted_at:
            raise FixedIncomeError("Publicación posterior a consulta")
        norm_sha = normalized_hash(
            [[r.series, r.observed_on.isoformat(), float(r.value), r.unit] for r in rows], events
        )
        snapshot = json.dumps(source_snapshot, sort_keys=True, ensure_ascii=False)
        digest = sha256(raw).hexdigest()
        batch = sha256(f"{source_id}|{url}|{parser}|{digest}|{snapshot}".encode()).hexdigest()
        # Validate before any write. Existing raw bytes must never be repaired implicitly.
        path = self.root / "raw" / digest / "source.bin"
        if path.exists() and sha256(path.read_bytes()).hexdigest() != digest:
            raise FixedIncomeError("Fallo de integridad del original: no se sobrescribe")
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("xb") as file:
                file.write(raw)
        except FileExistsError:
            if sha256(path.read_bytes()).hexdigest() != digest:
                raise FixedIncomeError("Fallo de integridad del original concurrente") from None
        with self.connect() as con:
            con.execute("BEGIN TRANSACTION")
            existing = con.execute(
                "SELECT normalized_sha256 FROM batches WHERE batch_id=?", [batch]
            ).fetchone()
            if existing and existing[0] != norm_sha:
                raise FixedIncomeError("Parser cambió sin nueva versión; no sustituir el lote")
            if not existing:
                con.execute(
                    "INSERT INTO batches VALUES (?,?,?,?,?,?,?,?,?)",
                    [
                        batch,
                        source_id,
                        digest,
                        url,
                        parser,
                        stamp,
                        norm_sha,
                        published_at,
                        snapshot,
                    ],
                )
                if rows:
                    con.executemany(
                        "INSERT INTO observations VALUES (?,?,?,?,?)",
                        [(batch, r.series, r.observed_on, r.value, r.unit) for r in rows],
                    )
                if events:
                    con.executemany(
                        "INSERT INTO events VALUES (?,?,?)",
                        [
                            (
                                batch,
                                e["event_id"],
                                json.dumps(e, ensure_ascii=False, sort_keys=True),
                            )
                            for e in events
                        ],
                    )
            receipt_id = sha256(f"{batch}|{stamp}".encode()).hexdigest()
            con.execute(
                "INSERT INTO receipts VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                [receipt_id, source_id, stamp, "ok", batch, None],
            )
            con.execute("COMMIT")
        return {
            "batch_id": batch,
            "raw_sha256": digest,
            "inserted": not bool(existing),
            "observations": len(rows),
            "events": len(events),
        }

    def record_error(self, source_id: str, consulted_at: datetime, detail: str):
        stamp = utc_stamp(consulted_at)
        digest = sha256(f"{source_id}|{stamp}|{detail}".encode()).hexdigest()
        with self.connect() as con:
            con.execute(
                "INSERT INTO receipts VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                [digest, source_id, stamp, "error", None, detail[:1000]],
            )

    def observations(self, known_at=None, history=False):
        if not self.db.exists():
            return []
        params = [utc_stamp(known_at)] if known_at else []
        where = " AND consulted_at <= ?" if known_at else ""
        query = (
            "WITH activations AS (SELECT batch_id, max(consulted_at) AS activated_at "
            "FROM receipts WHERE status='ok'"
            + where
            + " GROUP BY batch_id) "
            + """SELECT o.*, b.source_id, b.source_url, b.raw_sha256,
                   b.first_seen, b.published_at FROM observations o
                   JOIN batches b USING (batch_id) JOIN activations USING (batch_id)"""
        )
        if not history:
            query += " QUALIFY row_number() OVER (PARTITION BY series, observed_on "
            query += "ORDER BY activated_at DESC, first_seen DESC, batch_id DESC)=1"
        query += " ORDER BY series, observed_on"
        with self.connect(readonly=True) as con:
            cursor = con.execute(query, params)
            columns = [c[0] for c in cursor.description]
            return [
                {
                    k: v.isoformat() if hasattr(v, "isoformat") else v
                    for k, v in zip(columns, row, strict=True)
                }
                for row in cursor.fetchall()
            ]

    def events(self):
        if not self.db.exists():
            return []
        with self.connect(readonly=True) as con:
            activations = """WITH activations AS (SELECT batch_id, max(consulted_at) AS activated_at
                FROM receipts WHERE status='ok' GROUP BY batch_id) """
            latest = dict(
                con.execute(
                    activations
                    + """SELECT source_id, batch_id FROM batches
                JOIN activations USING (batch_id)
                WHERE source_id LIKE '%calendar' QUALIFY row_number() OVER (
                PARTITION BY source_id
                ORDER BY activated_at DESC, first_seen DESC, batch_id DESC)=1"""
                ).fetchall()
            )
            rows = con.execute(
                activations
                + """SELECT payload, source_url, raw_sha256, first_seen,
                source_id, batch_id FROM events JOIN batches USING (batch_id)
                JOIN activations USING (batch_id)
                QUALIFY row_number() OVER (PARTITION BY source_id, event_id
                ORDER BY activated_at DESC, first_seen DESC, batch_id DESC)=1"""
            )
            return [
                json.loads(payload)
                | {"source_url": url, "raw_sha256": digest, "first_seen": seen, "source_id": sid}
                | ({"status": "not_in_latest_calendar"} if latest.get(sid) != bid else {})
                for payload, url, digest, seen, sid, bid in rows.fetchall()
            ]

    def receipts(self):
        if not self.db.exists():
            return []
        with self.connect(readonly=True) as con:
            cursor = con.execute("SELECT * FROM receipts ORDER BY consulted_at DESC, receipt_id")
            columns = [c[0] for c in cursor.description]
            return [dict(zip(columns, r, strict=True)) for r in cursor.fetchall()]

    def batches(self):
        if not self.db.exists():
            return []
        with self.connect(readonly=True) as con:
            cursor = con.execute("SELECT * FROM batches ORDER BY first_seen, batch_id")
            columns = [c[0] for c in cursor.description]
            return [dict(zip(columns, r, strict=True)) for r in cursor.fetchall()]

    def verify(self):
        batches = self.batches()
        digests = {b["raw_sha256"] for b in batches}
        for digest in digests:
            path = self.root / "raw" / digest / "source.bin"
            if not path.is_file() or sha256(path.read_bytes()).hexdigest() != digest:
                raise FixedIncomeError(f"Fallo de integridad del original {digest}")
        if batches:
            with self.connect(readonly=True) as con:
                for batch in batches:
                    bid = batch["batch_id"]
                    rows = con.execute(
                        "SELECT series, observed_on, value, unit FROM observations "
                        "WHERE batch_id=?",
                        [bid],
                    ).fetchall()
                    events = con.execute("SELECT payload FROM events WHERE batch_id=?", [bid])
                    norm = normalized_hash(
                        [[s, d.isoformat(), v, u] for s, d, v, u in rows],
                        [json.loads(r[0]) for r in events.fetchall()],
                    )
                    expected = sha256(
                        (
                            f"{batch['source_id']}|{batch['source_url']}|"
                            f"{batch['parser']}|{batch['raw_sha256']}|"
                            f"{batch['source_snapshot']}"
                        ).encode()
                    ).hexdigest()
                    if norm != batch["normalized_sha256"] or expected != bid:
                        raise FixedIncomeError(f"Fallo de integridad del lote {bid}")
        return {"status": "verified", "raw_files": len(digests)}
