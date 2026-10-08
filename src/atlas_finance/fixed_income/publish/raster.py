"""Optional PNG/PDF rendering with Microsoft Edge headless. Never fails a build.

Edge output is not byte-deterministic, so the hashes go in a sidecar ``raster.json`` next to
the sealed files instead of the sealed artifact.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from atlas_finance.fixed_income.catalog.chain import sha256_bytes

TIMEOUT_SECONDS = 60
CREATE_NO_WINDOW = 0x08000000
EDGE_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)


def find_edge() -> Path | None:
    for candidate in EDGE_CANDIDATES:
        if Path(candidate).is_file():
            return Path(candidate)
    return None


def _run(edge: Path, args: list[str], profile: Path) -> str | None:
    command = [
        str(edge),
        "--headless",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--hide-scrollbars",
        f"--user-data-dir={profile}",
        *args,
    ]
    try:
        subprocess.run(
            command,
            capture_output=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def _entry(path: Path) -> dict | None:
    if path.is_file() and path.stat().st_size > 0:
        data = path.read_bytes()
        return {"sha256": sha256_bytes(data), "bytes": len(data)}
    return None


def rasterize(folder: Path) -> dict:
    """Render ``card.png`` and ``monitor.pdf`` into ``folder`` and write ``raster.json``."""
    result: dict = {"edge": None, "status": "edge_missing", "png": None, "pdf": None, "errors": []}
    try:
        edge = find_edge()
        if edge is not None:
            result["edge"] = str(edge)
            png, pdf = folder / "card.png", folder / "monitor.pdf"
            with tempfile.TemporaryDirectory(prefix="atlas-edge-") as scratch:
                profile = Path(scratch)
                if (folder / "card.svg").is_file():
                    error = _run(
                        edge,
                        [
                            "--window-size=1200,627",
                            f"--screenshot={png}",
                            (folder / "card.svg").resolve().as_uri(),
                        ],
                        profile / "png",
                    )
                    result["errors"] += [f"png: {error}"] if error else []
                if (folder / "page.html").is_file():
                    error = _run(
                        edge,
                        [
                            "--no-pdf-header-footer",
                            f"--print-to-pdf={pdf}",
                            (folder / "page.html").resolve().as_uri(),
                        ],
                        profile / "pdf",
                    )
                    result["errors"] += [f"pdf: {error}"] if error else []
            result["png"], result["pdf"] = _entry(png), _entry(pdf)
            if not result["png"]:
                png.unlink(missing_ok=True)
            if not result["pdf"]:
                pdf.unlink(missing_ok=True)
            result["status"] = "ok" if result["png"] and result["pdf"] else "failed"
    except Exception as exc:  # noqa: BLE001 - rasterization is optional by contract
        result["status"] = "failed"
        result["errors"].append(f"{type(exc).__name__}: {exc}")
    try:
        with (folder / "raster.json").open("xb") as handle:
            handle.write(json.dumps(result, ensure_ascii=True, indent=1, allow_nan=False).encode())
    except (OSError, ValueError):
        pass
    return result
