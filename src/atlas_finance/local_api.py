from __future__ import annotations

import json
from dataclasses import dataclass
from functools import partial
from hashlib import sha256
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from atlas_finance.academic import AcademicError
from atlas_finance.academic_api import AcademicApi
from atlas_finance.academic_library import MAX_PDF_BYTES, LibraryError
from atlas_finance.fixed_income import api as tes_api
from atlas_finance.frontend_data import (
    AtlasReadModel,
    FrontendDataError,
    FrontendDataNotFound,
    FrontendDataRequestError,
)
from atlas_finance.jobs import JobBusy, JobError, JobManager, JobNotFound, JobsDisabled

DEFAULT_CORS_ORIGINS = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:3000",
    "http://localhost:3000",
)
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
ACTION_HEADER = "X-Atlas-Action"
ACTION_HEADER_VALUE = "run"
STATIC_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".bcmap": "application/octet-stream",
    ".ttf": "font/ttf",
    ".pfb": "application/octet-stream",
    ".wasm": "application/wasm",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
}
# The terminal only loads its own bundle and talks to its own origin.
STATIC_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
    "object-src 'none'; worker-src 'self'; base-uri 'self'; frame-ancestors 'none'"
)


class LocalApiError(RuntimeError):
    """Raised when the local frontend gateway cannot start safely."""


@dataclass(frozen=True)
class ApiResponse:
    status: int
    payload: dict[str, object]


class AtlasApiRouter:
    def __init__(self, model: AtlasReadModel, jobs: JobManager | None = None) -> None:
        self.model = model
        self.jobs = jobs or JobManager(model.runtime_root, source_root=None, enabled=False)
        self.library = AcademicApi(model.runtime_root)

    def dispatch(self, path: str, query: dict[str, list[str]] | None = None) -> ApiResponse:
        query = query or {}
        segments = [segment for segment in path.split("/") if segment]
        if segments == ["api", "fixed-income", "status"]:
            from atlas_finance.fixed_income import FixedIncomeError
            from atlas_finance.fixed_income.status import fixed_income_status

            try:
                return ApiResponse(
                    HTTPStatus.OK, fixed_income_status(self.model.runtime_root, verify=False)
                )
            except (FixedIncomeError, OSError) as exc:
                return self._error(HTTPStatus.SERVICE_UNAVAILABLE, "fixed_income_error", str(exc))
        if segments == ["api", "project-focus"]:
            from atlas_finance import project_focus

            try:
                return ApiResponse(
                    HTTPStatus.OK, project_focus.load_focus().payload(self.model.runtime_root)
                )
            except project_focus.FocusError as exc:
                return self._error(HTTPStatus.SERVICE_UNAVAILABLE, "focus_error", str(exc))
        if segments[:2] == ["api", "tes"]:
            tes = tes_api.dispatch(self.model.runtime_root, segments, query)
            if tes is not None:
                return ApiResponse(*tes)
        if segments[:2] == ["api", "library"]:
            try:
                return ApiResponse(HTTPStatus.OK, self.library.project(segments, query))
            except (AcademicError, LibraryError, OSError) as exc:
                return self._error(HTTPStatus.BAD_REQUEST, "library_error", str(exc))
        try:
            payload = self._route(segments, query)
            return ApiResponse(HTTPStatus.OK, payload)
        except (FrontendDataNotFound, JobNotFound) as exc:
            return self._error(HTTPStatus.NOT_FOUND, "not_found", str(exc))
        except FrontendDataRequestError as exc:
            return self._error(HTTPStatus.BAD_REQUEST, "invalid_request", str(exc))
        except (FrontendDataError, OSError, json.JSONDecodeError) as exc:
            return self._error(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "projection_error",
                f"Atlas could not read a local artifact: {exc}",
            )

    def start_job(self, path: str) -> ApiResponse:
        """The only mutating route: launch one job from the closed catalogue."""
        segments = [segment for segment in path.split("/") if segment]
        if len(segments) != 4 or segments[:2] != ["api", "jobs"] or segments[3] != "run":
            return self._error(HTTPStatus.NOT_FOUND, "not_found", "unknown action")
        try:
            return ApiResponse(HTTPStatus.ACCEPTED, {"run": self.jobs.start(segments[2])})
        except JobsDisabled as exc:
            return self._error(HTTPStatus.FORBIDDEN, "jobs_disabled", str(exc))
        except JobNotFound as exc:
            return self._error(HTTPStatus.NOT_FOUND, "not_found", str(exc))
        except JobBusy as exc:
            return self._error(HTTPStatus.CONFLICT, "busy", str(exc))
        except (JobError, OSError) as exc:
            return self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "job_error", str(exc))

    def _route(self, segments: list[str], query: dict[str, list[str]]) -> dict[str, object]:
        if segments == ["api"]:
            return self.contract()
        if segments == ["api", "monitor"]:
            return self.model.monitor()
        if segments == ["api", "activity"]:
            return {**self.jobs.activity(), "lab": self.model.lab_status()}
        if segments == ["api", "lab", "status"]:
            return self.model.lab_status()
        if segments == ["api", "lab", "findings"]:
            return self.model.lab_findings()
        if segments == ["api", "lab", "trials"]:
            return self.model.lab_trials(limit=self._integer(query, "limit", default=100))
        if len(segments) == 4 and segments[:2] == ["api", "jobs"] and segments[3] == "log":
            return self.jobs.log_tail(segments[2])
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
        if segments == ["api", "quant", "reference"]:
            return self.model.reference_status()
        if segments == ["api", "economic-brain", "status"]:
            return self.model.economic_brain_status()
        if (
            len(segments) == 5
            and segments[:3] == ["api", "quant", "runs"]
            and segments[4] == "search-budget"
        ):
            return self.model.quant_search_budget(segments[3])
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

    def contract(self) -> dict[str, object]:
        return {
            "name": "Atlas Local API",
            "schema_version": 2,
            # Reads never change state. The single POST launches a job from a closed catalogue,
            # and only on a server that was started with that permission.
            "read_only": not self.jobs.enabled and not self.library.actions,
            "research_only": True,
            "investment_ready": False,
            "live_trading": False,
            "endpoints": [
                "GET /api/monitor",
                "GET /api/activity",
                "GET /api/lab/status",
                "GET /api/lab/findings",
                "GET /api/lab/trials",
                "GET /api/jobs/{run_id}/log",
                "POST /api/jobs/{job_id}/run",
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
                *tes_api.CONTRACT_ENDPOINTS,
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
        static_root: Path | None = None,
        **kwargs: Any,
    ) -> None:
        self.router = router
        self.allowed_origins = allowed_origins
        self.static_root = static_root
        super().__init__(*args, **kwargs)

    def do_GET(self) -> None:  # noqa: N802
        if not self._origin_allowed():
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"status": "error", "error": {"code": "origin_denied"}},
            )
            return
        parsed = urlsplit(self.path)
        segments = [unquote(s) for s in parsed.path.split("/") if s]
        if (
            len(segments) == 6
            and segments[:3] == ["api", "library", "papers"]
            and segments[4] == "pdf"
        ):
            self._send_pdf(segments[3], segments[5])
            return
        if tes_api.is_monitor_file_route(segments):
            self._send_tes_monitor_file(segments[4])
            return
        is_api = parsed.path == "/api" or parsed.path.startswith("/api/")
        if self.static_root is not None and not is_api:
            self._send_static(parsed.path)
            return
        response = self.router.dispatch(parsed.path, parse_qs(parsed.query))
        self._send_json(response.status, response.payload)

    def _send_tes_monitor_file(self, name: str) -> None:
        """Sealed monitor page/card bytes, under their own self-contained-page CSP."""
        sealed = tes_api.monitor_file(self.router.model.runtime_root, name)
        if sealed is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"status": "error", "error": {"code": "not_found"}, "live_trading": False},
            )
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Length", str(len(sealed.body)))
        self.send_header("Content-Type", sealed.content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", sealed.csp)
        origin = self.headers.get("Origin")
        if origin in self.allowed_origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.end_headers()
        try:
            self.wfile.write(sealed.body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return

    def _send_static(self, request_path: str) -> None:
        """Serve the built terminal; never a path outside the bundle, never a listing."""
        assert self.static_root is not None
        root = self.static_root.resolve()
        relative = unquote(request_path).lstrip("/") or "index.html"
        candidate = (root / relative).resolve()
        inside = candidate == root or root in candidate.parents
        if not inside or not candidate.is_file():
            if inside and not Path(relative).suffix:
                candidate = root / "index.html"  # client-side route
            if not inside or not candidate.is_file():
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"status": "error", "error": {"code": "not_found"}, "live_trading": False},
                )
                return
        content_type = STATIC_CONTENT_TYPES.get(candidate.suffix.lower())
        if content_type is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"status": "error", "error": {"code": "not_found"}, "live_trading": False},
            )
            return
        body = candidate.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", STATIC_CSP)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return

    def do_OPTIONS(self) -> None:  # noqa: N802
        if not self._origin_allowed():
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"status": "error", "error": {"code": "origin_denied"}},
            )
            return
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_common_headers(content_length=0)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header(
            "Access-Control-Allow-Headers",
            f"Content-Type, {ACTION_HEADER}, X-Atlas-Source, X-Atlas-Rights",
        )
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlsplit(self.path)
        segments = [unquote(s) for s in parsed.path.split("/") if s]
        if segments[:2] == ["api", "library"]:
            self._import_pdf(segments)
            return
        # A page from another site cannot set this header without a preflight, and the
        # preflight is refused for any origin that is not the terminal itself.
        origin = self.headers.get("Origin")
        own = getattr(self.server, "atlas_own_origins", ())
        trusted = origin in self.allowed_origins or origin in own
        if not trusted or self.headers.get(ACTION_HEADER) != ACTION_HEADER_VALUE:
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {
                    "status": "error",
                    "error": {"code": "action_denied", "message": "untrusted action request"},
                    "live_trading": False,
                },
            )
            return
        response = self.router.start_job(urlsplit(self.path).path)
        self._send_json(response.status, response.payload)

    def _send_pdf(self, paper_id: str, digest: str) -> None:
        try:
            path = self.router.library.store.resolve_pdf(paper_id, digest)
            body = path.read_bytes()
            if sha256(body).hexdigest() != digest:
                raise LibraryError("Fallo de integridad al leer el PDF")
        except (LibraryError, OSError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": {"message": str(exc)}})
            return
        self.send_response(HTTPStatus.OK)
        self._send_common_headers(content_length=len(body))
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Disposition", f'inline; filename="{digest}.pdf"')
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return

    def _import_pdf(self, segments: list[str]) -> None:
        origin = self.headers.get("Origin")
        own = getattr(self.server, "atlas_own_origins", ())
        if (
            not self.router.library.actions
            or origin not in (*self.allowed_origins, *own)
            or self.headers.get(ACTION_HEADER) != "import"
        ):
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"error": {"message": "Importación local deshabilitada o no autorizada"}},
            )
            return
        if (
            len(segments) != 5
            or segments[:3] != ["api", "library", "papers"]
            or segments[4] != "pdf"
        ):
            self._send_json(
                HTTPStatus.NOT_FOUND, {"error": {"message": "Ruta de importación desconocida"}}
            )
            return
        if self.headers.get("Content-Type") != "application/pdf":
            self._send_json(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                {"error": {"message": "Se requiere application/pdf"}},
            )
            return
        try:
            if self.headers.get("Transfer-Encoding"):
                raise LibraryError("Transfer-Encoding no admitido; declare Content-Length")
            size = int(self.headers.get("Content-Length", "0"))
            if size > MAX_PDF_BYTES:
                self._send_json(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    {"error": {"message": "PDF mayor a 32 MiB"}},
                )
                return
            if size <= 0:
                raise LibraryError("Content-Length debe ser positivo")
            self.router.library.store._paper(segments[3])
            source = unquote(self.headers.get("X-Atlas-Source", ""))
            rights = unquote(self.headers.get("X-Atlas-Rights", ""))
            self.router.library.store._metadata(source, "source")
            self.router.library.store._metadata(rights, "rights_basis")
            self.connection.settimeout(2)
            body = self.rfile.read(size)
            if len(body) != size:
                raise LibraryError("Cuerpo PDF incompleto; repita la importación")
            version = self.router.library.store.import_pdf(
                segments[3], body, source=source, rights_basis=rights
            )
        except (TimeoutError, LibraryError, ValueError, OSError) as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": {"message": str(exc) or "Cuerpo PDF incompleto; repita la importación"}},
            )
            return
        self._send_json(HTTPStatus.CREATED, {"version": version, "live_trading": False})

    def _origin_allowed(self) -> bool:
        origin = self.headers.get("Origin")
        own = getattr(self.server, "atlas_own_origins", ())
        return origin is None or origin in self.allowed_origins or origin in own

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


def build_server(
    runtime_root: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    allowed_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS,
    static_root: Path | None = None,
    source_root: Path | None = None,
    library_actions: bool = False,
) -> ThreadingHTTPServer:
    """Bind the loopback gateway; port 0 picks a free port for the desktop shell.

    Jobs can only be launched when source_root names the checkout that owns the .venv.
    """
    if host not in LOOPBACK_HOSTS:
        raise LocalApiError("Atlas Local API only binds to a loopback host")
    if not 0 <= port <= 65_535:
        raise LocalApiError("port must be between 0 and 65535")
    if static_root is not None and not (static_root / "index.html").is_file():
        raise LocalApiError(f"the built terminal is missing: {static_root}")
    jobs = JobManager(runtime_root, source_root=source_root, enabled=source_root is not None)
    router = AtlasApiRouter(AtlasReadModel(runtime_root), jobs)
    router.library.actions = library_actions
    handler = partial(
        AtlasRequestHandler,
        router=router,
        allowed_origins=tuple(dict.fromkeys(allowed_origins)),
        static_root=static_root,
    )
    server = ThreadingHTTPServer((host, port), handler)
    # A browser keeps idle speculative connections open; waiting for them on close would
    # leave the process alive holding the single-instance lock.
    server.daemon_threads = True
    server.block_on_close = False
    bound = server.server_port
    server.atlas_own_origins = (  # type: ignore[attr-defined]
        f"http://127.0.0.1:{bound}",
        f"http://localhost:{bound}",
    )
    return server


def serve_local_api(
    runtime_root: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    allowed_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS,
    static_root: Path | None = None,
    source_root: Path | None = None,
    library_actions: bool = False,
) -> None:
    if not 1 <= port <= 65_535:
        raise LocalApiError("port must be between 1 and 65535")
    with build_server(
        runtime_root,
        host=host,
        port=port,
        allowed_origins=allowed_origins,
        static_root=static_root,
        source_root=source_root,
        library_actions=library_actions,
    ) as server:
        print(
            json.dumps(
                {
                    "status": "ready",
                    "url": f"http://{host}:{port}/api",
                    "read_only": source_root is None and not library_actions,
                    "investment_ready": False,
                    "live_trading": False,
                },
                indent=2,
            ),
            flush=True,
        )
        server.serve_forever(poll_interval=0.25)
