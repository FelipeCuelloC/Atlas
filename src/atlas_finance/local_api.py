from __future__ import annotations

import json
from dataclasses import dataclass
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from atlas_finance.frontend_data import (
    AtlasReadModel,
    FrontendDataError,
    FrontendDataNotFound,
    FrontendDataRequestError,
)

DEFAULT_CORS_ORIGINS = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:3000",
    "http://localhost:3000",
)
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class LocalApiError(RuntimeError):
    """Raised when the local frontend gateway cannot start safely."""


@dataclass(frozen=True)
class ApiResponse:
    status: int
    payload: dict[str, object]


class AtlasApiRouter:
    def __init__(self, model: AtlasReadModel) -> None:
        self.model = model

    def dispatch(self, path: str, query: dict[str, list[str]] | None = None) -> ApiResponse:
        query = query or {}
        segments = [segment for segment in path.split("/") if segment]
        try:
            payload = self._route(segments, query)
            return ApiResponse(HTTPStatus.OK, payload)
        except FrontendDataNotFound as exc:
            return self._error(HTTPStatus.NOT_FOUND, "not_found", str(exc))
        except FrontendDataRequestError as exc:
            return self._error(HTTPStatus.BAD_REQUEST, "invalid_request", str(exc))
        except (FrontendDataError, OSError, json.JSONDecodeError) as exc:
            return self._error(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "projection_error",
                f"Atlas could not read a local artifact: {exc}",
            )

    def _route(self, segments: list[str], query: dict[str, list[str]]) -> dict[str, object]:
        if segments == ["api"]:
            return self.contract()
        if segments == ["api", "health"]:
            return self.model.health()
        if segments == ["api", "status"]:
            return self.model.status()
        if segments == ["api", "watchlist"]:
            return self.model.watchlist()
        if len(segments) == 3 and segments[:2] == ["api", "companies"]:
            return self.model.company(segments[2])
        if len(segments) == 4 and segments[:2] == ["api", "companies"]:
            return self.model.company_resource(
                segments[2],
                segments[3],
                offset=self._integer(query, "offset", default=0),
                limit=self._integer(query, "limit", default=500),
            )
        if segments == ["api", "quant", "runs"]:
            return self.model.quant_runs(limit=self._integer(query, "limit", default=50))
        if len(segments) == 4 and segments[:3] == ["api", "quant", "runs"]:
            return self.model.quant_run(segments[3])
        if len(segments) == 5 and segments[:3] == ["api", "quant", "runs"]:
            return self.model.quant_table(
                segments[3],
                segments[4],
                offset=self._integer(query, "offset", default=0),
                limit=self._integer(query, "limit", default=2_000),
            )
        if segments == ["api", "world", "runs"]:
            return self.model.world_runs(limit=self._integer(query, "limit", default=50))
        if segments == ["api", "world", "latest"]:
            return self.model.latest_world()
        if len(segments) == 4 and segments[:3] == ["api", "world", "runs"]:
            return self.model.world_run(segments[3])
        if len(segments) == 5 and segments[:3] == ["api", "world", "runs"]:
            return self.model.world_table(
                segments[3],
                segments[4],
                offset=self._integer(query, "offset", default=0),
                limit=self._integer(query, "limit", default=2_000),
            )
        if segments == ["api", "world-agents", "runs"]:
            return self.model.world_agent_runs(limit=self._integer(query, "limit", default=50))
        if segments == ["api", "world-agents", "latest"]:
            return self.model.latest_world_agents()
        if segments == ["api", "audits", "latest"]:
            return self.model.latest_audit()
        if segments == ["api", "automation", "runs"]:
            return self.model.automation_runs(limit=self._integer(query, "limit", default=20))
        if segments == ["api", "operations", "runs"]:
            return self.model.operations_runs(limit=self._integer(query, "limit", default=50))
        if segments == ["api", "operations", "latest"]:
            return self.model.latest_operations()
        if segments == ["api", "shadow", "runs"]:
            return self.model.shadow_runs(limit=self._integer(query, "limit", default=50))
        if segments == ["api", "shadow", "latest"]:
            return self.model.latest_shadow()
        if segments == ["api", "phase4", "runs"]:
            return self.model.phase4_runs(limit=self._integer(query, "limit", default=50))
        if segments == ["api", "phase4", "latest"]:
            return self.model.latest_phase4()
        if segments == ["api", "phase4", "status"]:
            return self.model.phase4_status()
        if segments == ["api", "decisions", "runs"]:
            return self.model.decision_runs(limit=self._integer(query, "limit", default=50))
        if segments == ["api", "decisions", "latest"]:
            return self.model.latest_decisions()
        if segments == ["api", "work", "runs"]:
            return self.model.work_runs(limit=self._integer(query, "limit", default=50))
        if segments == ["api", "work", "latest"]:
            return self.model.latest_work()
        if segments == ["api", "drafts", "runs"]:
            return self.model.draft_runs(limit=self._integer(query, "limit", default=50))
        if segments == ["api", "drafts", "latest"]:
            return self.model.latest_drafts()
        if segments == ["api", "draft-preflight", "runs"]:
            return self.model.draft_preflight_runs(limit=self._integer(query, "limit", default=50))
        if segments == ["api", "draft-preflight", "latest"]:
            return self.model.latest_draft_preflight()
        if segments == ["api", "draft-reviews", "runs"]:
            return self.model.draft_review_runs(limit=self._integer(query, "limit", default=50))
        if segments == ["api", "draft-reviews", "latest"]:
            return self.model.latest_draft_reviews()
        raise FrontendDataNotFound(f"unknown endpoint: /{'/'.join(segments)}")

    @staticmethod
    def contract() -> dict[str, object]:
        return {
            "name": "Atlas Local Read API",
            "schema_version": 1,
            "read_only": True,
            "research_only": True,
            "investment_ready": False,
            "live_trading": False,
            "endpoints": [
                "GET /api/health",
                "GET /api/status",
                "GET /api/watchlist",
                "GET /api/companies/{ticker}",
                "GET /api/companies/{ticker}/{resource}",
                "GET /api/quant/runs",
                "GET /api/quant/runs/{run_id}",
                "GET /api/quant/runs/{run_id}/{table}",
                "GET /api/world/runs",
                "GET /api/world/latest",
                "GET /api/world/runs/{run_id}",
                "GET /api/world/runs/{run_id}/{table}",
                "GET /api/world-agents/runs",
                "GET /api/world-agents/latest",
                "GET /api/audits/latest",
                "GET /api/automation/runs",
                "GET /api/operations/runs",
                "GET /api/operations/latest",
                "GET /api/shadow/runs",
                "GET /api/shadow/latest",
                "GET /api/phase4/runs",
                "GET /api/phase4/latest",
                "GET /api/phase4/status",
                "GET /api/decisions/runs",
                "GET /api/decisions/latest",
                "GET /api/work/runs",
                "GET /api/work/latest",
                "GET /api/drafts/runs",
                "GET /api/drafts/latest",
                "GET /api/draft-preflight/runs",
                "GET /api/draft-preflight/latest",
                "GET /api/draft-reviews/runs",
                "GET /api/draft-reviews/latest",
            ],
            "company_resources": [
                "market",
                "financials",
                "evidence",
                "valuation",
                "alerts",
                "thesis",
                "manifest",
            ],
            "quant_tables": [
                "equity",
                "baseline-monthly",
                "baseline-buy-hold",
                "folds",
                "fold-metrics",
                "decisions",
                "positions",
                "trades",
                "strategy-comparison",
                "strategy-fold-metrics",
                "fundamentals-pit",
                "capacity-summary",
                "capacity-trades",
                "optimized-equity",
                "optimization-diagnostics",
                "execution-impact-summary",
                "execution-impact-trades",
                "execution-intraday",
                "robustness-cost",
                "oos-returns",
                "statistical-evidence",
                "forward-evaluations",
            ],
            "world_tables": [
                "sources",
                "entities",
                "relations",
                "events",
                "event-links",
                "macro-observations",
                "trade-flows",
                "exposures",
                "exposure-paths",
                "risk-summary",
            ],
        }

    @staticmethod
    def _integer(query: dict[str, list[str]], name: str, *, default: int) -> int:
        values = query.get(name)
        if not values:
            return default
        try:
            return int(values[0])
        except ValueError as exc:
            raise FrontendDataRequestError(f"{name} must be an integer") from exc

    @staticmethod
    def _error(status: int, code: str, message: str) -> ApiResponse:
        return ApiResponse(
            status,
            {
                "status": "error",
                "error": {"code": code, "message": message},
                "live_trading": False,
            },
        )


class AtlasRequestHandler(BaseHTTPRequestHandler):
    server_version = "AtlasLocalAPI/1"
    sys_version = ""

    def __init__(
        self,
        *args: Any,
        router: AtlasApiRouter,
        allowed_origins: tuple[str, ...],
        **kwargs: Any,
    ) -> None:
        self.router = router
        self.allowed_origins = allowed_origins
        super().__init__(*args, **kwargs)

    def do_GET(self) -> None:  # noqa: N802
        if not self._origin_allowed():
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"status": "error", "error": {"code": "origin_denied"}},
            )
            return
        parsed = urlsplit(self.path)
        response = self.router.dispatch(parsed.path, parse_qs(parsed.query))
        self._send_json(response.status, response.payload)

    def do_OPTIONS(self) -> None:  # noqa: N802
        if not self._origin_allowed():
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"status": "error", "error": {"code": "origin_denied"}},
            )
            return
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_common_headers(content_length=0)
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        self._send_json(
            HTTPStatus.METHOD_NOT_ALLOWED,
            {
                "status": "error",
                "error": {"code": "read_only", "message": "only GET is allowed"},
                "live_trading": False,
            },
        )

    def _origin_allowed(self) -> bool:
        origin = self.headers.get("Origin")
        return origin is None or origin in self.allowed_origins

    def _send_json(self, status: int, payload: dict[str, object]) -> None:
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self._send_common_headers(content_length=len(body))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # Browsers legitimately cancel stale GETs during navigation or React development
            # replays. The response is read-only and has no server-side effect to roll back.
            return

    def _send_common_headers(self, *, content_length: int) -> None:
        self.send_header("Content-Length", str(content_length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        origin = self.headers.get("Origin")
        if origin in self.allowed_origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def log_message(self, format: str, *args: Any) -> None:
        return


def serve_local_api(
    runtime_root: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    allowed_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS,
) -> None:
    if host not in LOOPBACK_HOSTS:
        raise LocalApiError("Atlas Local API only binds to a loopback host")
    if not 1 <= port <= 65_535:
        raise LocalApiError("port must be between 1 and 65535")
    router = AtlasApiRouter(AtlasReadModel(runtime_root))
    handler = partial(
        AtlasRequestHandler,
        router=router,
        allowed_origins=tuple(dict.fromkeys(allowed_origins)),
    )
    with ThreadingHTTPServer((host, port), handler) as server:
        print(
            json.dumps(
                {
                    "status": "ready",
                    "url": f"http://{host}:{port}/api",
                    "read_only": True,
                    "investment_ready": False,
                    "live_trading": False,
                },
                indent=2,
            ),
            flush=True,
        )
        server.serve_forever(poll_interval=0.25)
