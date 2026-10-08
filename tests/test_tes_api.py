from __future__ import annotations

import json
import sys
import threading
import types
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from test_tes_analytics_build import make_store

from atlas_finance.fixed_income import FixedIncomeError
from atlas_finance.fixed_income import api as tes_api
from atlas_finance.fixed_income.analytics.build import build
from atlas_finance.fixed_income.bizdays import add_business_days, load_closures
from atlas_finance.fixed_income.store import FixedIncomeStore
from atlas_finance.frontend_data import AtlasReadModel
from atlas_finance.local_api import AtlasApiRouter, build_server


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    runtime = tmp_path_factory.mktemp("tes-api") / "rt"
    _, days = make_store(runtime)
    manifest = build(runtime)
    return runtime, days, manifest


def stub(monkeypatch, name, **functions):
    module = types.ModuleType(f"atlas_finance.fixed_income.{name}")
    for key, value in functions.items():
        setattr(module, key, value)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    return module


def get(runtime, path, **query):
    router = AtlasApiRouter(AtlasReadModel(runtime))
    response = router.dispatch(path, {k: [v] for k, v in query.items()})
    return response.status, response.payload


def assert_flags(payload):
    assert payload["recommendation"] is None
    assert payload["investment_ready"] is False
    assert payload["live_trading"] is False


# ---- summary ------------------------------------------------------------------------------


def test_summary_without_data_is_cheap_and_creates_nothing(tmp_path, monkeypatch):
    runtime = tmp_path / "rt"
    stub(monkeypatch, "publish", publication_gate=lambda: {"reviewed": False})
    monkeypatch.setattr(FixedIncomeStore, "verify", lambda self: pytest.fail("hashing"))
    status, payload = get(runtime, "/api/tes/summary")
    assert status == 200
    assert payload["data_date"] is None and payload["stale"] is True
    assert payload["business_days_behind"] is None and payload["build_id"] is None
    assert payload["latest_monitor"] is None and payload["inbox_pending"] == 0
    assert payload["publication"] == {"reviewed": False}
    assert payload["conventions_verified"] is False
    assert_flags(payload)
    assert not runtime.exists()


def test_summary_counts_business_days_behind_and_inbox(built, monkeypatch):
    runtime, days, manifest = built
    last = days[-1]
    closures = load_closures()
    stub(
        monkeypatch,
        "publish",
        publication_gate=lambda: {"reviewed": True},
        latest_monitor=lambda rt: {"instance_id": "m1", "as_of": "2026-09-25", "dir": "x"},
    )
    monkeypatch.setattr(tes_api, "_today", lambda: add_business_days(last, 2, closures))
    monkeypatch.setattr(FixedIncomeStore, "verify", lambda self: pytest.fail("hashing"))
    status, payload = get(runtime, "/api/tes/summary")
    assert status == 200
    assert payload["as_of"] == last.isoformat() == payload["data_date"]
    assert payload["business_days_behind"] == 2 and payload["stale"] is False
    assert payload["build_id"] == manifest["build_id"]
    assert payload["publication"] == {"reviewed": True}
    assert payload["latest_monitor"] == {"instance_id": "m1", "as_of": "2026-09-25"}
    monkeypatch.setattr(tes_api, "_today", lambda: add_business_days(last, 8, closures))
    assert get(runtime, "/api/tes/summary")[1]["stale"] is True
    inbox = runtime / "fixed-income" / "inbox"
    (inbox / "processed").mkdir(parents=True)
    (inbox / "waiting.csv").write_text("x")
    (inbox / "processed" / "done.csv").write_text("x")
    try:
        assert get(runtime, "/api/tes/summary")[1]["inbox_pending"] == 1
    finally:
        (inbox / "waiting.csv").unlink()
        (inbox / "processed" / "done.csv").unlink()


# ---- analytics and series -----------------------------------------------------------------


def test_analytics_latest_serves_the_sealed_snapshot_or_404(built, tmp_path):
    runtime, days, manifest = built
    status, payload = get(runtime, "/api/tes/analytics/latest")
    sealed = json.loads((runtime / manifest["path"] / "snapshot.json").read_text("utf-8"))
    assert status == 200 and payload == sealed
    assert payload["build_id"] == manifest["build_id"]
    status, payload = get(tmp_path / "nothing", "/api/tes/analytics/latest")
    assert status == 404 and payload["error"]["code"] == "no_analytics"
    assert_flags(payload)


def test_series_selects_ids_rejects_unknown_and_defaults_to_all(built):
    runtime, _, manifest = built
    sealed = json.loads((runtime / manifest["path"] / "timeseries.json").read_text("utf-8"))
    status, payload = get(runtime, "/api/tes/series", ids="cop_1y,slope_10_1")
    assert status == 200 and list(payload["series"]) == ["cop_1y", "slope_10_1"]
    assert payload["dates"] == sealed["dates"]
    assert payload["series"]["cop_1y"] == sealed["series"]["cop_1y"]
    assert_flags(payload)
    status, payload = get(runtime, "/api/tes/series")
    assert status == 200 and set(payload["series"]) == set(sealed["series"])
    status, payload = get(runtime, "/api/tes/series", ids="cop_1y,nope")
    assert status == 400 and "nope" in payload["error"]["message"]
    assert get(runtime, "/api/tes/series", ids="policy_rate")[0] == 200


# ---- bond ---------------------------------------------------------------------------------


def bond(runtime, **query):
    return get(runtime, "/api/tes/bond", **query)


def test_bond_known_answers(tmp_path):
    status, payload = bond(tmp_path / "rt", coupon="10", maturity_years="5", **{"yield": "10"})
    assert status == 200
    assert payload["price"]["clean"] == pytest.approx(100.0, abs=1e-9)
    assert payload["price"]["accrued"] == 0.0
    assert payload["risk"]["modified"] == pytest.approx(3.7908, abs=1e-4)
    assert payload["yield"] == pytest.approx(10.0)
    assert payload["inputs"]["frequency"] == 1
    status, payload = bond(tmp_path / "rt", coupon="0", maturity_years="5", **{"yield": "10"})
    assert payload["price"]["clean"] == pytest.approx(62.0921, abs=1e-4)
    assert payload["risk"]["macaulay"] == pytest.approx(5.0)
    assert_flags(payload)
    assert payload["conventions_verified"] is False
    assert (
        payload["exactness"]["price"] == "exact" and payload["exactness"]["from_curve"] == "model"
    )


def test_bond_price_input_round_trips_to_yield(tmp_path):
    status, payload = bond(tmp_path / "rt", coupon="10", maturity_years="5", price="100")
    assert status == 200 and payload["yield"] == pytest.approx(10.0, abs=1e-8)
    assert payload["inputs"]["given"] == "price"
    _, discount = bond(tmp_path / "rt", coupon="10", maturity_years="5", price="90")
    assert discount["yield"] > 10.0


def test_bond_parallel_scenarios_reprice_at_shifted_yield(tmp_path):
    _, payload = bond(tmp_path / "rt", coupon="10", maturity_years="5", **{"yield": "10"})
    by_id = {s["id"]: s for s in payload["scenarios"]}
    assert set(by_id) == {f"parallel_{d}_{n}" for d in ("up", "down") for n in (25, 50, 100)}
    assert by_id["parallel_up_100"]["price_change_pct"] == pytest.approx(
        (sum(c * 1.11**-t for t, c in [(1, 10), (2, 10), (3, 10), (4, 10), (5, 110)]) / 100 - 1)
        * 100
    )
    assert all(s["price_change_pct"] < 0 for s in payload["scenarios"] if s["shock_bp"] > 0)
    assert all(s["price_change_pct"] > 0 for s in payload["scenarios"] if s["shock_bp"] < 0)
    assert by_id["parallel_up_25"]["label"] == "Paralelo +25 pb"


def test_bond_from_curve_only_inside_the_supported_range(built):
    runtime, _, _ = built
    snapshot = get(runtime, "/api/tes/analytics/latest")[1]
    node5 = snapshot["nodes"]["cop"]["5"]
    # A 5-year zero priced on the curve reproduces the 5-year node exactly.
    status, payload = bond(runtime, coupon="0", maturity_years="5", **{"yield": "10"})
    assert status == 200 and payload["from_curve_reason"] is None
    assert payload["from_curve"]["price"]["clean"] == pytest.approx(100 / (1 + node5 / 100) ** 5)
    assert payload["from_curve"]["yield"] == pytest.approx(node5, abs=1e-6)
    assert payload["from_curve_as_of"] == snapshot["as_of"]
    # Annual 8y: every flow between 1y and 10y.
    assert bond(runtime, coupon="8", maturity_years="8", **{"yield": "9"})[1]["from_curve"]
    # Non-integer maturity puts a flow before 1y; beyond 10y runs off the curve: no extrapolation.
    for maturity in ("5.5", "12", "0.75"):
        status, payload = bond(runtime, coupon="8", maturity_years=maturity, **{"yield": "9"})
        assert status == 200 and payload["from_curve"] is None
        assert "fuera del rango" in payload["from_curve_reason"]
    # Semiannual coupons start at 0.5y.
    _, payload = bond(runtime, coupon="8", maturity_years="5", frequency="2", **{"yield": "9"})
    assert payload["from_curve"] is None and payload["inputs"]["frequency"] == 2


def test_bond_without_a_sealed_curve_has_no_from_curve(tmp_path):
    _, payload = bond(tmp_path / "rt", coupon="8", maturity_years="5", **{"yield": "9"})
    assert payload["from_curve"] is None and "analítica" in payload["from_curve_reason"]


@pytest.mark.parametrize(
    "query",
    [
        {"coupon": "60", "maturity_years": "5", "yield": "10"},
        {"coupon": "-1", "maturity_years": "5", "yield": "10"},
        {"coupon": "10", "maturity_years": "0", "yield": "10"},
        {"coupon": "10", "maturity_years": "41", "yield": "10"},
        {"coupon": "10", "maturity_years": "5", "yield": "10", "frequency": "3"},
        {"coupon": "10", "maturity_years": "5", "yield": "10", "frequency": "1.5"},
        {"coupon": "10", "maturity_years": "5", "yield": "10", "price": "100"},
        {"coupon": "10", "maturity_years": "5"},
        {"coupon": "10", "yield": "10"},
        {"maturity_years": "5", "yield": "10"},
        {"coupon": "x", "maturity_years": "5", "yield": "10"},
        {"coupon": "nan", "maturity_years": "5", "yield": "10"},
        {"coupon": "10", "maturity_years": "5", "yield": "inf"},
        {"coupon": "10", "maturity_years": "5", "yield": "900"},
        {"coupon": "10", "maturity_years": "5", "price": "0"},
        {"coupon": "10", "maturity_years": "5", "price": "5000"},
    ],
)
def test_bond_rejects_invalid_inputs(tmp_path, query):
    status, payload = bond(tmp_path / "rt", **query)
    assert status == 400 and payload["error"]["code"] == "invalid_request"
    assert_flags(payload)


def test_bond_accepts_the_range_limits(tmp_path):
    runtime = tmp_path / "rt"
    assert bond(runtime, coupon="0", maturity_years="40", frequency="4", **{"yield": "7"})[0] == 200
    assert bond(runtime, coupon="50", maturity_years="0.25", **{"yield": "7"})[0] == 200


# ---- catalog and forecasts ----------------------------------------------------------------


def test_catalog_instance_and_forecast_routes(tmp_path, monkeypatch):
    envelope = {"schema": "tes.curva.v1", "product_id": "curva", "instance_id": "abc"}
    seen = []

    def read_instance(runtime, product, instance):
        seen.append((product, instance))
        if instance == "gone":
            raise FixedIncomeError("no existe")
        return dict(envelope)

    stub(
        monkeypatch,
        "catalog",
        list_instances=lambda runtime: [
            {"product_id": "curva", "instances": [{"instance_id": "abc"}]}
        ],
        read_instance=read_instance,
    )
    stub(
        monkeypatch,
        "forecasts",
        forecasts_payload=lambda runtime: {"forecasts": [], "scoring": {}},
    )
    runtime = tmp_path / "rt"
    status, payload = get(runtime, "/api/tes/catalog")
    assert status == 200 and payload["products"][0]["instances"][0]["instance_id"] == "abc"
    assert_flags(payload)
    status, payload = get(runtime, "/api/tes/catalog/curva/abc")
    assert status == 200 and payload["product_id"] == "curva" and seen == [("curva", "abc")]
    assert_flags(payload)
    assert get(runtime, "/api/tes/catalog/curva/gone")[0] == 404
    assert get(runtime, "/api/tes/catalog/..%2F/abc")[0] == 400
    assert get(runtime, "/api/tes/catalog/cu rva/abc")[0] == 400
    assert len(seen) == 2
    status, payload = get(runtime, "/api/tes/forecasts")
    assert status == 200 and payload["scoring"] == {} and payload["forecasts"] == []
    assert_flags(payload)


def test_unavailable_sibling_modules_answer_503_not_500(tmp_path, monkeypatch):
    for name in ("catalog", "forecasts"):
        monkeypatch.setitem(sys.modules, f"atlas_finance.fixed_income.{name}", None)
    assert get(tmp_path / "rt", "/api/tes/catalog")[0] == 503
    assert get(tmp_path / "rt", "/api/tes/forecasts")[0] == 503


def test_unknown_tes_route_is_404_and_other_paths_are_not_ours(tmp_path):
    assert get(tmp_path / "rt", "/api/tes/nope")[0] == 404
    assert get(tmp_path / "rt", "/api/tes/monitor/latest/page.html")[0] == 404
    assert tes_api.dispatch(tmp_path, ["api", "monitor"], {}) is None
    assert tes_api.dispatch(tmp_path, ["api", "teste"], {}) is None


def test_contract_lists_tes_and_existing_fixed_income_routes(tmp_path):
    status, payload = get(tmp_path / "rt", "/api")
    listed = set(payload["endpoints"])
    assert status == 200
    for route in (
        "GET /api/tes/summary",
        "GET /api/tes/analytics/latest",
        "GET /api/tes/series",
        "GET /api/tes/bond",
        "GET /api/tes/catalog",
        "GET /api/tes/catalog/{product}/{instance}",
        "GET /api/tes/forecasts",
        "GET /api/tes/monitor/latest/{page.html|card.svg|card.png}",
        "GET /api/fixed-income/status",
        "GET /api/project-focus",
        "GET /api/library",
    ):
        assert route in listed, route
    assert "GET /api/work/latest" in listed


def test_polled_status_uses_the_cached_integrity_mode(tmp_path, monkeypatch):
    from atlas_finance.fixed_income import status as status_module

    calls = []

    def fake(runtime, as_of=None, verify=True):
        calls.append(verify)
        return {"status": "empty"}

    monkeypatch.setattr(status_module, "fixed_income_status", fake)
    assert get(tmp_path / "rt", "/api/fixed-income/status")[0] == 200
    assert calls == [False]


# ---- loopback server: monitor files and POST guards ---------------------------------------


class Served:
    def __init__(self, runtime: Path) -> None:
        self.server = build_server(runtime, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_port
        self.origin = f"http://127.0.0.1:{self.port}"

    def request(self, path, method="GET", **headers):
        request = urllib.request.Request(
            self.origin + path,
            data=b"" if method == "POST" else None,
            method=method,
            headers=headers,
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as error:
            return error.code, dict(error.headers), error.read()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def served(tmp_path):
    runtime = tmp_path / "rt"
    runtime.mkdir()
    server = Served(runtime)
    yield server, runtime
    server.close()


HTML = b"<!doctype html><style>b{color:red}</style><svg><rect/></svg><b>monitor</b>"
SVG = b"<svg xmlns='http://www.w3.org/2000/svg'><rect/></svg>"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def seal_monitor(runtime, monkeypatch, *, files=("page.html", "card.svg"), where=None):
    directory = (
        where or runtime / "fixed-income" / "catalog" / "monitor-semanal" / "2026-09-25" / "m1"
    )
    directory.mkdir(parents=True, exist_ok=True)
    content = {"page.html": HTML, "card.svg": SVG, "card.png": PNG}
    for name in files:
        (directory / name).write_bytes(content[name])
    stub(
        monkeypatch,
        "publish",
        latest_monitor=lambda rt: {
            "instance_id": "m1",
            "as_of": "2026-09-25",
            "dir": str(directory),
            "files": list(files),
        },
    )
    return directory


def test_monitor_files_are_served_with_type_and_restrictive_csp(served, monkeypatch):
    server, runtime = served
    seal_monitor(runtime, monkeypatch)
    status, headers, body = server.request("/api/tes/monitor/latest/page.html")
    assert status == 200 and body == HTML
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    csp = headers["Content-Security-Policy"]
    assert "default-src 'none'" in csp and "style-src 'unsafe-inline'" in csp
    assert "script" not in csp and "connect-src" not in csp
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"] == "no-store"
    status, headers, body = server.request("/api/tes/monitor/latest/card.svg")
    assert status == 200 and body == SVG and headers["Content-Type"] == "image/svg+xml"
    status, _, body = server.request("/api/tes/monitor/latest/card.png")
    assert status == 404 and json.loads(body)["status"] == "error"


def test_monitor_png_content_type(served, monkeypatch):
    server, runtime = served
    seal_monitor(runtime, monkeypatch, files=("card.png",))
    status, headers, body = server.request("/api/tes/monitor/latest/card.png")
    assert status == 200 and body == PNG and headers["Content-Type"] == "image/png"


def test_monitor_absent_is_404(served, monkeypatch):
    server, _ = served
    assert server.request("/api/tes/monitor/latest/page.html")[0] == 404
    stub(monkeypatch, "publish", latest_monitor=lambda rt: None)
    assert server.request("/api/tes/monitor/latest/page.html")[0] == 404


def test_monitor_route_serves_only_the_three_names_and_stays_inside_the_runtime(
    served, monkeypatch, tmp_path
):
    server, runtime = served
    directory = seal_monitor(runtime, monkeypatch)
    (directory / "manifest.json").write_text("{}")
    (runtime / "secret.txt").write_text("secreto")
    for path in (
        "/api/tes/monitor/latest/manifest.json",
        "/api/tes/monitor/latest/..%2F..%2F..%2F..%2F..%2Fsecret.txt",
        "/api/tes/monitor/latest/%2E%2E",
        "/api/tes/monitor/latest/page.html%00",
        "/api/tes/monitor/latest/PAGE.HTML",
        "/api/tes/monitor/latest/page.html/extra",
    ):
        status, _, body = server.request(path)
        assert status == 404 and b"secreto" not in body, path
    # A latest_monitor pointing outside <runtime>/fixed-income is never served.
    outside = tmp_path / "outside"
    seal_monitor(runtime, monkeypatch, where=outside)
    assert server.request("/api/tes/monitor/latest/page.html")[0] == 404


def test_post_still_requires_the_action_header_and_a_trusted_origin(served):
    server, runtime = served
    job = "/api/jobs/tes-update/run"
    assert server.request(job, "POST", **{"X-Atlas-Action": "run"})[0] == 403
    assert server.request(job, "POST", Origin=server.origin)[0] == 403
    foreign = server.request(job, "POST", Origin="http://evil.example", **{"X-Atlas-Action": "run"})
    assert foreign[0] == 403
    status, _, body = server.request(job, "POST", Origin=server.origin, **{"X-Atlas-Action": "run"})
    # Trusted, but this server was started read-only: nothing is launched.
    assert status == 403 and json.loads(body)["error"]["code"] == "jobs_disabled"
    # The TES read routes are not actions.
    status, _, body = server.request(
        "/api/tes/summary", "POST", Origin=server.origin, **{"X-Atlas-Action": "run"}
    )
    assert status == 404 and json.loads(body)["error"]["code"] == "not_found"
    assert not (runtime / "jobs").exists()


def test_json_routes_work_over_http(served):
    server, _ = served
    status, headers, body = server.request("/api/tes/summary")
    payload = json.loads(body)
    assert status == 200 and headers["Content-Type"].startswith("application/json")
    assert payload["stale"] is True and payload["live_trading"] is False
