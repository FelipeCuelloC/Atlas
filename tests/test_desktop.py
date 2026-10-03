from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from atlas_finance import runtime
from atlas_finance.desktop.app import DesktopError, start_desktop_server
from atlas_finance.local_api import LocalApiError, build_server


def _dist(root: Path) -> Path:
    dist = root / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>Atlas</title>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('atlas')", encoding="utf-8")
    (dist / "assets" / "notes.txt").write_text("not a web asset", encoding="utf-8")
    (root / "secret.txt").write_text("outside the bundle", encoding="utf-8")
    return dist


def _get(url: str, **headers: str) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


def test_desktop_server_serves_terminal_and_read_only_api(tmp_path: Path) -> None:
    desktop = start_desktop_server(tmp_path / "runtime", _dist(tmp_path))
    try:
        status, headers, body = _get(desktop.url)
        asset = _get(desktop.url + "assets/app.js")
        api_status, api_headers, api_body = _get(desktop.url + "api")
        route = _get(desktop.url + "operations")
        own_origin = _get(desktop.url + "api", Origin=desktop.url.rstrip("/"))
        foreign = _get(desktop.url + "api", Origin="http://evil.example")
        post = urllib.request.Request(desktop.url + "api", data=b"{}", method="POST")
        with pytest.raises(urllib.error.HTTPError) as rejected:
            urllib.request.urlopen(post, timeout=5)
    finally:
        desktop.stop()

    assert status == 200 and b"<title>Atlas</title>" in body
    assert headers["Content-Type"].startswith("text/html")
    assert "script-src 'self'" in headers["Content-Security-Policy"]
    assert asset[0] == 200 and asset[1]["Content-Type"].startswith("text/javascript")
    assert api_status == 200 and json.loads(api_body)["read_only"] is True
    assert api_headers["Content-Security-Policy"].startswith("default-src 'none'")
    assert route[0] == 200 and b"<title>Atlas</title>" in route[2]
    assert own_origin[0] == 200 and foreign[0] == 403
    assert rejected.value.code == 405
    assert desktop.url.startswith("http://127.0.0.1:")


def test_static_serving_never_leaves_the_bundle(tmp_path: Path) -> None:
    desktop = start_desktop_server(tmp_path / "runtime", _dist(tmp_path))
    try:
        traversal = _get(desktop.url + "..%2Fsecret.txt")
        encoded = _get(desktop.url + "assets/..%2F..%2Fsecret.txt")
        unknown_type = _get(desktop.url + "assets/notes.txt")
        missing = _get(desktop.url + "assets/missing.js")
    finally:
        desktop.stop()

    assert traversal[0] == 404 and b"outside the bundle" not in traversal[2]
    assert encoded[0] == 404 and b"outside the bundle" not in encoded[2]
    assert unknown_type[0] == 404
    assert missing[0] == 404


def test_api_without_terminal_keeps_returning_json_not_files(tmp_path: Path) -> None:
    server = build_server(tmp_path, port=0)
    try:
        assert server.server_address[0] == "127.0.0.1"
    finally:
        server.server_close()
    with pytest.raises(LocalApiError, match="loopback"):
        build_server(tmp_path, host="0.0.0.0", port=0)
    with pytest.raises(DesktopError, match="servidor local"):
        start_desktop_server(tmp_path, tmp_path / "no-dist")


def test_frozen_build_reuses_the_pointed_runtime(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv(runtime.ATLAS_HOME_ENV, raising=False)
    monkeypatch.delenv(runtime.ATLAS_CONFIG_ENV, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "bundle"), raising=False)

    with pytest.raises(RuntimeError, match="install-desktop"):
        runtime.default_runtime_root()
    pointer = runtime.home_pointer_path()
    pointer.parent.mkdir(parents=True)
    pointer.write_text(
        json.dumps(
            {"runtime_root": str(tmp_path / "ledgers"), "config_root": str(tmp_path / "cfg")}
        ),
        encoding="utf-8",
    )

    assert runtime.default_runtime_root() == (tmp_path / "ledgers").resolve()
    assert runtime.config_root() == (tmp_path / "cfg").resolve()
    assert runtime.frontend_dist() == (tmp_path / "bundle").resolve() / "frontend_dist"


def test_source_checkout_ignores_the_desktop_pointer(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv(runtime.ATLAS_HOME_ENV, raising=False)
    monkeypatch.delenv(runtime.ATLAS_CONFIG_ENV, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    pointer = runtime.home_pointer_path()
    pointer.parent.mkdir(parents=True)
    pointer.write_text(json.dumps({"runtime_root": str(tmp_path / "other")}), encoding="utf-8")

    assert runtime.default_runtime_root() == (runtime.repository_root() / ".atlas-runtime")
    assert runtime.config_root() == runtime.repository_root() / "config"


def test_icon_generator_writes_a_valid_multi_size_ico(tmp_path: Path) -> None:
    import importlib.util
    import struct

    spec = importlib.util.spec_from_file_location("make_icon", Path("packaging/make_icon.py"))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    target = tmp_path / "atlas.ico"

    module.build_icon(target)

    data = target.read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind, count) == (0, 1, len(module.SIZES))
    first_offset = struct.unpack("<I", data[18:22])[0]
    assert data[first_offset : first_offset + 8] == b"\x89PNG\r\n\x1a\n"
