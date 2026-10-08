# ruff: noqa: E501
"""Hand-written SVG primitives. Output is deterministic: fixed float format, no timestamps,
no random ids, system fonts and a dark-on-light palette that prints well."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from html import escape

FONT = "'Segoe UI', Arial, Helvetica, sans-serif"
INK = "#111111"
MUTED = "#555555"
GRID = "#d9d9d9"
AXIS = "#333333"
BAND = "#f1f1f1"
SERIES = ("#1f3a5f", "#c2571a", "#2a7f62", "#7a4d9b", "#6b6b6b")


def n(value: float) -> str:
    """Fixed two-decimal float, never ``-0.00``."""
    text = f"{value:.2f}"
    return "0.00" if text == "-0.00" else text


def esc(value: object) -> str:
    return escape(str(value), quote=True)


def text(
    x: float,
    y: float,
    content: object,
    *,
    size: float = 11,
    weight: str = "normal",
    anchor: str = "start",
    fill: str = INK,
    rotate: float | None = None,
) -> str:
    transform = f' transform="rotate({n(rotate)} {n(x)} {n(y)})"' if rotate is not None else ""
    return (
        f'<text x="{n(x)}" y="{n(y)}" font-family="{FONT}" font-size="{n(size)}" '
        f'font-weight="{weight}" text-anchor="{anchor}" fill="{fill}"{transform}>'
        f"{esc(content)}</text>"
    )


def line(x1, y1, x2, y2, *, stroke=GRID, width=1.0, dash: str | None = None) -> str:
    dashed = f' stroke-dasharray="{dash}"' if dash else ""
    return (
        f'<line x1="{n(x1)}" y1="{n(y1)}" x2="{n(x2)}" y2="{n(y2)}" stroke="{stroke}" '
        f'stroke-width="{n(width)}"{dashed}/>'
    )


def rect(x, y, w, h, *, fill="none", stroke="none", width=1.0) -> str:
    return (
        f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="{n(width)}"/>'
    )


def nice_ticks(lo: float, hi: float, target: int = 5) -> list[float]:
    if not (math.isfinite(lo) and math.isfinite(hi)):
        return [0.0, 1.0]
    if hi - lo < 1e-9:
        lo, hi = lo - 0.5, hi + 0.5
    raw = (hi - lo) / max(1, target)
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)
    first = math.floor(lo / step) * step
    ticks, value = [], first
    while value <= hi + step * 1e-9:
        ticks.append(round(value, 10))
        value += step
    return ticks


def _svg(width: int, height: int, title: str, body: Sequence[str], *, standalone=False) -> str:
    ns = ' xmlns="http://www.w3.org/2000/svg"' if standalone else ""
    return (
        f'<svg{ns} viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="{esc(title)}"><title>{esc(title)}</title>'
        + "".join(body)
        + "</svg>"
    )


class _Frame:
    def __init__(self, width, height, left, right, top, bottom, xr, yr):
        self.left, self.right, self.top, self.bottom = left, width - right, top, height - bottom
        self.xr, self.yr = xr, yr

    def x(self, value: float) -> float:
        span = self.xr[1] - self.xr[0] or 1.0
        return self.left + (value - self.xr[0]) / span * (self.right - self.left)

    def y(self, value: float) -> float:
        span = self.yr[1] - self.yr[0] or 1.0
        return self.bottom - (value - self.yr[0]) / span * (self.bottom - self.top)


def _extent(values: Sequence[float], pad: float = 0.08) -> tuple[float, float]:
    lo, hi = min(values), max(values)
    margin = (hi - lo) * pad or 0.5
    return lo - margin, hi + margin


def _axes(
    frame: _Frame,
    xticks: Sequence[tuple[float, str]],
    yticks: Sequence[float],
    y_fmt: Callable[[float], str],
    x_label: str,
    y_label: str,
    width: int,
    height: int,
) -> list[str]:
    out = []
    for tick in yticks:
        y = frame.y(tick)
        out.append(line(frame.left, y, frame.right, y))
        out.append(text(frame.left - 5, y + 3.5, y_fmt(tick), size=10, anchor="end", fill=MUTED))
    for value, label in xticks:
        x = frame.x(value)
        out.append(line(x, frame.bottom, x, frame.bottom + 4, stroke=AXIS))
        out.append(text(x, frame.bottom + 15, label, size=10, anchor="middle", fill=MUTED))
    out.append(line(frame.left, frame.bottom, frame.right, frame.bottom, stroke=AXIS))
    out.append(line(frame.left, frame.top, frame.left, frame.bottom, stroke=AXIS))
    if x_label:
        out.append(
            text((frame.left + frame.right) / 2, height - 5, x_label, size=10, anchor="middle")
        )
    if y_label:
        out.append(
            text(11, (frame.top + frame.bottom) / 2, y_label, size=10, anchor="middle", rotate=-90)
        )
    return out


def _legend(items: Sequence[tuple[str, str, bool]], x: float, y: float) -> list[str]:
    out, cursor = [], x
    for name, color, dashed in items:
        out.append(
            line(
                cursor,
                y - 3.5,
                cursor + 16,
                y - 3.5,
                stroke=color,
                width=2.0,
                dash="4,3" if dashed else None,
            )
        )
        out.append(text(cursor + 20, y, name, size=10))
        cursor += 28 + 5.6 * len(name)
    return out


def _path(points: Sequence[tuple[float, float]], frame: _Frame) -> str:
    return " ".join(
        f"{'M' if i == 0 else 'L'}{n(frame.x(px))} {n(frame.y(py))}"
        for i, (px, py) in enumerate(points)
    )


def line_chart(
    series: Sequence[dict],
    *,
    width: int = 520,
    height: int = 240,
    title: str = "",
    x_label: str = "",
    y_label: str = "",
    x_ticks: Sequence[tuple[float, str]] | None = None,
    y_fmt: Callable[[float], str] = lambda v: f"{v:.1f}",
) -> str:
    """Line chart. ``series`` items: name, points [(x, y)], optional color, dash, markers."""
    drawn = [s for s in series if s.get("points")]
    if not drawn:
        return _svg(
            width,
            height,
            title,
            [text(width / 2, height / 2, "Sin datos", anchor="middle", fill=MUTED)],
        )
    xs = [p[0] for s in drawn for p in s["points"]]
    ys = [p[1] for s in drawn for p in s["points"]]
    yr = _extent(ys)
    yticks = nice_ticks(*yr)
    yr = (min(yr[0], yticks[0]), max(yr[1], yticks[-1]))
    xr = (min(xs), max(xs))
    frame = _Frame(width, height, 44, 12, 30, 34, xr, yr)
    xt = list(x_ticks) if x_ticks is not None else [(v, f"{v:g}") for v in nice_ticks(*xr)]
    body = [text(frame.left, 13, title, size=12, weight="bold")] if title else []
    body += _axes(frame, xt, yticks, y_fmt, x_label, y_label, width, height)
    legend = []
    for i, s in enumerate(drawn):
        color = s.get("color") or SERIES[i % len(SERIES)]
        dashed = bool(s.get("dash"))
        body.append(
            f'<path d="{_path(s["points"], frame)}" fill="none" stroke="{color}" stroke-width="{n(s.get("width", 1.6))}" '
            f'stroke-linejoin="round"' + (' stroke-dasharray="5,3"' if dashed else "") + "/>"
        )
        if s.get("markers"):
            for px, py in s["points"]:
                body.append(
                    f'<circle cx="{n(frame.x(px))}" cy="{n(frame.y(py))}" r="3" fill="{color}"/>'
                )
        legend.append((s["name"], color, dashed))
    body += _legend(legend, frame.left, 26 if title else 12)
    return _svg(width, height, title or "Gráfico de líneas", body)


def curve_chart(
    curves: Sequence[dict],
    *,
    width: int = 520,
    height: int = 250,
    title: str = "",
    x_label: str = "Plazo (años)",
    y_label: str = "Tasa (%)",
    standalone: bool = False,
    show_key: bool = True,
) -> str:
    """Tenor-x chart. Each curve: name, color, nodes [(t, y)] (published, round markers) and
    model [(t, y)] drawn dashed. A curve with nodes and no model joins its nodes dashed."""
    drawn = [c for c in curves if c.get("nodes") or c.get("model")]
    if not drawn:
        return _svg(
            width,
            height,
            title,
            [text(width / 2, height / 2, "Sin datos", anchor="middle", fill=MUTED)],
            standalone=standalone,
        )
    pts = [p for c in drawn for p in (c.get("nodes") or []) + (c.get("model") or [])]
    xr = (min(p[0] for p in pts), max(p[0] for p in pts))
    yr = _extent([p[1] for p in pts])
    yticks = nice_ticks(*yr)
    yr = (min(yr[0], yticks[0]), max(yr[1], yticks[-1]))
    frame = _Frame(width, height, 44, 14, 30, 34, xr, yr)
    xticks = [(float(t), f"{t:g}") for t in range(int(math.ceil(xr[0])), int(xr[1]) + 1)]
    body = [text(frame.left, 13, title, size=12, weight="bold")] if title else []
    body += _axes(frame, xticks, yticks, lambda v: f"{v:.1f}", x_label, y_label, width, height)
    legend = []
    for i, c in enumerate(drawn):
        color = c.get("color") or SERIES[i % len(SERIES)]
        path = c.get("model") or c.get("nodes")
        thick = n(c.get("width", 2.0))
        body.append(
            f'<path d="{_path(path, frame)}" fill="none" stroke="{color}" stroke-width="{thick}" '
            f'stroke-dasharray="5,3" stroke-linejoin="round"/>'
        )
        for px, py in c.get("nodes") or []:
            body.append(
                f'<circle cx="{n(frame.x(px))}" cy="{n(frame.y(py))}" r="3.4" fill="{color}" '
                f'stroke="#ffffff" stroke-width="1"/>'
            )
        legend.append((c["name"], color, True))
    body += _legend(legend, frame.left, 26 if title else 12)
    if show_key:
        body.append(
            text(
                width - 6,
                12,
                "círculos: nodos publicados; trazo punteado: modelo entre nodos",
                size=9,
                anchor="end",
                fill=MUTED,
            )
        )
    return _svg(width, height, title or "Curva", body, standalone=standalone)


def percentile_bars(
    rows: Sequence[dict],
    *,
    width: int = 520,
    title: str = "",
    label_width: int = 190,
    row_height: int = 17,
) -> str:
    """Horizontal 0-100 percentile bars. Rows: label, pct (None -> n.d.), text (right side)."""
    top = 30 if title else 14
    height = top + row_height * len(rows) + 22
    left, right = label_width, width - 70
    body = [text(4, 13, title, size=12, weight="bold")] if title else []
    for tick in (0, 50, 100):
        x = left + (right - left) * tick / 100
        body.append(line(x, top - 4, x, height - 18, dash="2,3"))
        body.append(text(x, height - 6, f"{tick}", size=9, anchor="middle", fill=MUTED))
    for i, row in enumerate(rows):
        y = top + i * row_height
        body.append(text(4, y + 11, row["label"], size=10))
        body.append(rect(left, y + 3, right - left, 9, fill=BAND))
        pct = row.get("pct")
        if pct is None:
            body.append(text(left + 4, y + 11, "n.d.", size=9, fill=MUTED))
        else:
            x = left + (right - left) * max(0.0, min(100.0, pct)) / 100
            body.append(rect(left, y + 3, x - left, 9, fill="#c9d3e0"))
            body.append(rect(x - 1.5, y + 1, 3, 13, fill=SERIES[0]))
        body.append(text(width - 4, y + 11, row.get("text", ""), size=10, anchor="end"))
    return _svg(width, height, title or "Percentiles", body)


def table_fragment(
    header: Sequence[str],
    rows: Sequence[Sequence[object]],
    col_widths: Sequence[float],
    *,
    x: float = 0,
    y: float = 0,
    row_height: float = 18,
    size: float = 11,
    aligns: Sequence[str] | None = None,
) -> str:
    aligns = aligns or ["start"] + ["end"] * (len(col_widths) - 1)

    def cell(col: int, row_y: float, value: object, *, bold=False) -> str:
        left = x + sum(col_widths[:col])
        anchor = aligns[col]
        px = left + (col_widths[col] - 4 if anchor == "end" else 4)
        return text(px, row_y, value, size=size, weight="bold" if bold else "normal", anchor=anchor)

    out = [rect(x, y, sum(col_widths), row_height, fill=BAND)]
    out += [cell(i, y + row_height - 5, h, bold=True) for i, h in enumerate(header)]
    for r, row in enumerate(rows, start=1):
        top = y + r * row_height
        out.append(line(x, top, x + sum(col_widths), top, stroke=GRID))
        out += [cell(i, top + row_height - 5, v) for i, v in enumerate(row)]
    return "<g>" + "".join(out) + "</g>"


def table(
    header: Sequence[str],
    rows: Sequence[Sequence[object]],
    col_widths: Sequence[float],
    *,
    title: str = "",
    row_height: float = 18,
    size: float = 11,
    aligns: Sequence[str] | None = None,
) -> str:
    """Standalone SVG table."""
    top = 24 if title else 4
    width = int(sum(col_widths)) + 2
    height = int(top + row_height * (len(rows) + 1) + 4)
    body = [text(2, 14, title, size=12, weight="bold")] if title else []
    body.append(
        table_fragment(
            header, rows, col_widths, x=1, y=top, row_height=row_height, size=size, aligns=aligns
        )
    )
    return _svg(width, height, title or "Tabla", body)
