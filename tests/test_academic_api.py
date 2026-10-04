import http.client
import json
import threading

import pytest

from atlas_finance.local_api import build_server

PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"


@pytest.fixture
def api(tmp_path):
    server = build_server(tmp_path, port=0, allowed_origins=(), library_actions=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, tmp_path
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def request(server, method, path, content=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
    connection.request(method, path, body=content, headers=headers or {})
    response = connection.getresponse()
    result = response.status, response.read(), dict(response.headers)
    connection.close()
    return result


def headers(server):
    return {
        "Origin": f"http://127.0.0.1:{server.server_port}",
        "X-Atlas-Action": "import",
        "Content-Type": "application/pdf",
        "X-Atlas-Source": "Local authorized copy",
        "X-Atlas-Rights": "Private reading",
    }


def test_get_does_not_write(api):
    server, root = api
    status, body, _ = request(server, "GET", "/api/library")
    assert status == 200
    assert len(json.loads(body)["papers"]) >= 10
    assert not (root / "library").exists()
    _, gateway, _ = request(server, "GET", "/api")
    assert json.loads(gateway)["read_only"] is False


def test_import_and_repeat_then_read(api):
    server, _ = api
    path = "/api/library/papers/markowitz-1952/pdf"
    status, body, _ = request(server, "POST", path, PDF, headers(server))
    assert status == 201
    receipt = json.loads(body)["version"]
    second, data, _ = request(server, "POST", path, PDF, headers(server))
    assert second == 201
    assert json.loads(data)["version"] == receipt
    status, data, response_headers = request(server, "GET", path + "/" + receipt["sha256"])
    assert status == 200 and data == PDF
    assert response_headers["Content-Type"] == "application/pdf"


@pytest.mark.parametrize(
    "change",
    [{"Origin": "https://evil.example"}, {"X-Atlas-Action": "run"}, {"Content-Type": "text/plain"}],
)
def test_import_requires_action_header_and_trusted_origin(api, change):
    server, root = api
    status, _, _ = request(
        server, "POST", "/api/library/papers/markowitz-1952/pdf", PDF, {**headers(server), **change}
    )
    assert status in (400, 403, 415)
    assert not (root / "library").exists()


def test_readonly_server_denies_import(tmp_path):
    server = build_server(tmp_path, port=0, allowed_origins=())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, _, _ = request(
            server, "POST", "/api/library/papers/markowitz-1952/pdf", PDF, headers(server)
        )
        assert status == 403
        assert not (tmp_path / "library").exists()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


def test_oversize_returns_413_before_read(api):
    server, root = api
    status, _, _ = request(
        server,
        "POST",
        "/api/library/papers/markowitz-1952/pdf",
        b"",
        {**headers(server), "Content-Length": str(33 * 1024 * 1024)},
    )
    assert status == 413
    assert not (root / "library").exists()


def test_short_body_returns_actionable_error(api):
    server, _ = api
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=4)
    connection.request(
        "POST",
        "/api/library/papers/markowitz-1952/pdf",
        body=b"%PDF-",
        headers={**headers(server), "Content-Length": "100"},
    )
    response = connection.getresponse()
    assert response.status == 400
    assert b"error" in response.read()
    connection.close()


def test_pdf_path_traversal_denied(api):
    server, _ = api
    for path in (
        "/api/library/papers/../pdf/" + "a" * 64,
        "/api/library/papers/markowitz-1952/pdf/%2e%2e%2fsecrets",
    ):
        status, _, _ = request(server, "GET", path)
        assert status in (400, 404)


def test_library_cli_parsers():
    from atlas_finance.cli import build_parser

    parser = build_parser()
    args = parser.parse_args(
        [
            "library-import",
            "--paper-id",
            "markowitz-1952",
            "--file",
            "copy.pdf",
            "--source",
            "local",
            "--rights-basis",
            "private",
        ]
    )
    assert args.paper_id == "markowitz-1952"
    assert parser.parse_args(["library-status"]).command == "library-status"


def test_import_preflight_allows_declared_metadata_headers(tmp_path):
    server = build_server(
        tmp_path, port=0, library_actions=True, allowed_origins=("http://127.0.0.1:5173",)
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, _, response_headers = request(
            server,
            "OPTIONS",
            "/api/library/papers/markowitz-1952/pdf",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": (
                    "x-atlas-source,x-atlas-rights,x-atlas-action,content-type"
                ),
            },
        )
        assert status == 204
        allowed = response_headers["Access-Control-Allow-Headers"].lower()
        assert "x-atlas-source" in allowed and "x-atlas-rights" in allowed
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)
