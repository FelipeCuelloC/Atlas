# ruff: noqa: E501
"""Compose the weekly monitor content and render it as one HTML page and one 1200x627 card.

``compose`` returns plain JSON-able data (it is what gets sealed). ``render_page`` and
``render_card`` are pure functions of that data plus the instance id, so the sealed files
are reproducible byte for byte.
"""

from __future__ import annotations

from datetime import date
from html import escape

from atlas_finance.fixed_income.publish import svg
from atlas_finance.project_focus import DISCLAIMER

SECTIONS = {
    "curva": ("cop_1y", "cop_5y", "cop_10y", "slope_10_1", "spread_1y_policy"),
    "forwards": ("fwd_1y4y", "fwd_5y5y", "fwd_1y9y"),
    "inflacion": (
        "bei_1y",
        "bei_5y",
        "bei_10y",
        "bei_fwd_5y5y",
        "real_policy_ex_ante",
        "real_policy_ex_post",
    ),
}
KEY_IDS = tuple(i for ids in SECTIONS.values() for i in ids)
CARD_IDS = ("cop_10y", "slope_10_1", "bei_5y", "real_policy_ex_ante", "fwd_5y5y")
CARD_LABELS = {
    "cop_10y": "TES COP 10a (%)",
    "slope_10_1": "Pendiente 10a-1a (pb)",
    "bei_5y": "Inflación implícita 5a (%)",
    "real_policy_ex_ante": "Tasa real política ex ante (%)",
    "fwd_5y5y": "Forward 5a x 5a (%)",
}
EXACT_TAG = {"published": "publicado", "exact": "exacto", "model": "modelo"}
MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
CURVE_COLORS = {
    "today": svg.SERIES[0],
    "1w": svg.SERIES[1],
    "1m": svg.SERIES[2],
    "1y": svg.SERIES[4],
}
DRAFT_TEXT = "BORRADOR PRIVADO"
ND = "n.d."


def f(value, digits: int = 2) -> str:
    if value is None:
        return ND
    return f"{value:.{digits}f}".replace(".", ",")


def signed(value, unit: str = "pb") -> str:
    if value is None:
        return ND
    return f"{value:+.0f} {unit}".replace("-", "-")


def pctl(value) -> str:
    return ND if value is None else f"{value:.0f}"


def value_text(m: dict) -> str:
    return (
        f(m.get("value"), 2) + (" %" if m.get("unit") == "pct" else " pb")
        if m.get("value") is not None
        else ND
    )


def stale_text(days: int) -> str:
    return f"DATOS ATRASADOS {days} días hábiles"


# ---------------------------------------------------------------------------- compose


def _curve_block(snapshot: dict, key: str) -> dict:
    curve = snapshot.get("curve") or {}
    tenors = curve.get("tenors") or []
    ns = curve.get(f"{key}_ns") or []
    history = curve.get("history") or {}
    nodes = (snapshot.get("nodes") or {}).get(key) or {}
    block = {
        "tenors": tenors,
        "ns": ns,
        "nodes": {"today": nodes},
        "dates": {"today": snapshot.get("as_of")},
    }
    for label in ("1w", "1m", "1y"):
        h = history.get(label) or {}
        if h.get(key):
            block["nodes"][label] = h[key]
            block["dates"][label] = h.get("date")
    return block


def _sample(dates: list[str], ids: tuple[str, ...], series: dict, step=5, span=260):
    tail = slice(max(0, len(dates) - span), len(dates))
    out = {}
    for sid in ids:
        pts = [
            (d, v)
            for d, v in zip(dates[tail], series.get(sid, [])[tail], strict=False)
            if v is not None
        ]
        out[sid] = pts[::step] + ([pts[-1]] if pts and (len(pts) - 1) % step else [])
    return out


LIMITS = [
    "Las tasas son estimaciones de la curva cero cupón que publica el Banco de la República, no precios de cierre negociados de un TES individual.",
    "Hay solo tres nodos publicados por curva (1, 5 y 10 años). Lo que se dibuja entre ellos es un modelo Nelson-Siegel de ajuste exacto: no hay residuos ni medida de bondad de ajuste.",
    "La inflación implícita es aritmética entre la curva en pesos y la UVR; no es una expectativa pura: incluye primas de liquidez y de riesgo de inflación y el rezago de indexación de la UVR.",
    "La tasa real ex ante compara una tasa a un día con una expectativa a un año; la ex post usa el IPC anual ya publicado, con rezago.",
    "Los bonos par, el riesgo, el carry y el roll son hipotéticos sobre la curva modelada y sin tasa de fondeo; no son un TES en circulación.",
    "Los percentiles usan la versión actual de la serie, no lo que se conocía en cada fecha.",
    "Los pronósticos son probabilidades escritas por una persona; con pocos resueltos el puntaje no demuestra habilidad.",
    "Análisis educativo, no asesoría de inversión. Este monitor no recomienda comprar ni vender nada.",
]
LIMIT_CONVENTIONS = (
    "Las convenciones (capitalización efectiva anual de las tasas cero, base 365, cupón anual, "
    "política efectiva anual) son supuestos sin verificar contra la metodología oficial. Si la "
    "tasa publicada fuera continua en vez de efectiva anual, el nivel del nodo de 10 años "
    "cambiaría unos 89 pb (13,06 % continuo equivale a 13,95 % efectivo) y se propagaría a "
    "forwards, tasas par e inflación implícita."
)


def compose(
    analytics,
    forecasts: dict,
    gate: dict,
    stale_days: int | None,
    stale_limit: int,
    sources: list[dict],
) -> dict:
    snap, ts = analytics.snapshot, analytics.timeseries
    by_id = {m["id"]: m for m in snap.get("metrics") or []}
    fields = (
        "id",
        "label",
        "unit",
        "value",
        "exactness",
        "change_1w",
        "change_1m",
        "change_1y",
        "pctile_1y",
        "pctile_5y",
    )
    metrics = [{k: by_id[i].get(k) for k in fields} for i in KEY_IDS if i in by_id]
    verified = bool((snap.get("conventions") or {}).get("verified"))
    stale = bool(stale_days is not None and stale_days > stale_limit)
    chart = _sample(
        ts.get("dates", []), ("bei_5y", "bei_10y", "real_policy_ex_ante"), ts.get("series", {})
    )
    upcoming = list((snap.get("events") or {}).get("upcoming") or [])[:6]
    limits = list(LIMITS)
    if not verified:
        limits.insert(2, LIMIT_CONVENTIONS)
    return {
        "title": "Monitor semanal TES Colombia",
        "as_of": analytics.as_of,
        "analytics_build_id": analytics.build_id,
        "stamps": {
            "draft": not gate["reviewed"],
            "publication_note": gate.get("note", ""),
            "stale": stale,
            "stale_business_days": stale_days,
            "stale_limit": stale_limit,
            "conventions_verified": verified,
        },
        "curves": {"cop": _curve_block(snap, "cop"), "uvr": _curve_block(snap, "uvr")},
        "metrics": metrics,
        "chart": chart,
        "par_bonds": snap.get("par_bonds") or [],
        "scenarios": snap.get("scenarios") or [],
        "events": upcoming,
        "forecasts": {"forecasts": forecasts["forecasts"], "scoring": forecasts["scoring"]},
        "limits": limits,
        "flags": snap.get("flags") or [],
        "sources": {
            "attribution": snap.get("attribution") or [],
            "inputs": sources,
            "analytics_version": snap.get("analytics_version"),
        },
        "disclaimer": snap.get("disclaimer") or DISCLAIMER,
        "recommendation": None,
        "investment_ready": False,
        "live_trading": False,
    }


# ---------------------------------------------------------------------------- charts


def _curve_chart(
    c: dict,
    key: str,
    *,
    width=520,
    height=250,
    only=("today", "1w", "1m", "1y"),
    title="",
    standalone=False,
):
    block = c["curves"][key]
    curves = []
    for label in only:
        nodes = block["nodes"].get(label)
        if not nodes:
            continue
        pts = [
            (float(t), v)
            for t, v in sorted(nodes.items(), key=lambda kv: float(kv[0]))
            if v is not None
        ]
        name = (
            "Hoy"
            if label == "today"
            else {"1w": "1 sem.", "1m": "1 mes", "1y": "Hace 1 año"}[label]
        )
        if len(only) == 2 and label != "today" and block["dates"].get(label):
            name += f" ({block['dates'][label]})"
        curve = {
            "name": name,
            "color": CURVE_COLORS[label],
            "nodes": pts,
            "width": 2.2 if label == "today" else 1.4,
        }
        if label == "today" and block["ns"] and block["tenors"]:
            curve["model"] = [
                (float(t), v)
                for t, v in zip(block["tenors"], block["ns"], strict=False)
                if v is not None
            ]
        curves.append(curve)
    return svg.curve_chart(curves, width=width, height=height, title=title, standalone=standalone)


def _ordinal(day: str) -> float:
    return float(date.fromisoformat(day).toordinal())


def _time_chart(c: dict, *, width=520, height=250) -> str:
    series, ticks = [], []
    names = {
        "bei_5y": "Inflación implícita 5a (%)",
        "bei_10y": "Inflación implícita 10a (%)",
        "real_policy_ex_ante": "Tasa real política ex ante (%)",
    }
    allpts = []
    for i, (sid, pts) in enumerate(c["chart"].items()):
        if pts:
            series.append(
                {
                    "name": names[sid],
                    "points": [(_ordinal(d), v) for d, v in pts],
                    "color": svg.SERIES[i],
                    "width": 1.6,
                }
            )
            allpts += [d for d, _ in pts]
    if allpts:
        first, last = date.fromisoformat(min(allpts)), date.fromisoformat(max(allpts))
        year, month = first.year, first.month
        while date(year, month, 1) <= last:
            day = date(year, month, 1)
            if day >= first and month in (1, 4, 7, 10):
                ticks.append((float(day.toordinal()), f"{MONTHS[month - 1]} {str(year)[2:]}"))
            month += 1
            if month == 13:
                year, month = year + 1, 1
    return svg.line_chart(
        series,
        width=width,
        height=height,
        title="Inflación implícita y tasa real, último año",
        x_ticks=ticks or None,
        y_fmt=lambda v: f"{v:.1f}".replace(".", ","),
    )


def _percentile_chart(c: dict, *, width=520) -> str:
    rows = []
    for m in c["metrics"]:
        rows.append(
            {"label": m["label"], "pct": m["pctile_1y"], "text": f"p{pctl(m['pctile_1y'])}"}
        )
    return svg.percentile_bars(
        rows, width=width, title="Percentil frente al último año (0 = mínimo, 100 = máximo)"
    )


# ---------------------------------------------------------------------------- HTML

CSS = """
@page{size:A4;margin:9mm}
*{box-sizing:border-box}
html{-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{margin:0 auto;max-width:194mm;padding:8px;background:#fff;color:#111;font:9pt/1.32 'Segoe UI',Arial,Helvetica,sans-serif}
h1{font-size:15pt;margin:0 0 2px}h2{font-size:10pt;margin:9px 0 3px;border-bottom:1.5px solid #333;padding-bottom:1px}
.sub{color:#444;margin:0 0 5px}.stamps{margin:4px 0}
.stamp{display:inline-block;border:2px solid #7a1f1f;color:#7a1f1f;font-weight:700;padding:1px 8px;margin:0 6px 3px 0}
.stamp.soft{border-color:#555;color:#333}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:1px 4px;text-align:right;border-bottom:1px solid #ddd;vertical-align:top}
th{background:#f1f1f1;border-bottom:1px solid #333}th:first-child,td:first-child{text-align:left}
td.l,th.l{text-align:left}.tag{font-size:7.5pt;border:1px solid #888;padding:0 3px;color:#333}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}.grid>div{min-width:0}
svg{max-width:100%;height:auto;display:block}
section{break-inside:avoid}
ul{margin:2px 0 2px 16px;padding:0}li{margin:1px 0}
.small{font-size:7.5pt;color:#444;word-break:break-all}.mono{font-family:Consolas,monospace}
footer{margin-top:8px;border-top:1.5px solid #333;padding-top:3px;font-size:8pt}
a{color:#1f3a5f}
"""


def _tag(exactness: str | None) -> str:
    return f'<span class="tag">{escape(EXACT_TAG.get(exactness or "", exactness or ND))}</span>'


def _metric_rows(c: dict, ids) -> str:
    rows = []
    for m in c["metrics"]:
        if m["id"] in ids:
            rows.append(
                "<tr>"
                f"<td>{escape(m['label'])}</td><td>{escape(value_text(m))}</td>"
                f"<td>{signed(m['change_1w'])}</td><td>{signed(m['change_1m'])}</td><td>{signed(m['change_1y'])}</td>"
                f"<td>{pctl(m['pctile_1y'])}</td><td>{pctl(m['pctile_5y'])}</td><td class='l'>{_tag(m['exactness'])}</td></tr>"
            )
    head = "<tr><th>Métrica</th><th>Valor</th><th>Δ 1 sem.</th><th>Δ 1 mes</th><th>Δ 1 año</th><th>Pct. 1a</th><th>Pct. 5a</th><th class='l'>Exactitud</th></tr>"
    return f"<table>{head}{''.join(rows)}</table>"


def _par_table(c: dict) -> str:
    def cr(b, h):
        r = (b.get("carry_roll") or {}).get(h) or {}
        return f(r.get("total_bp"), 0) if r.get("total_bp") is not None else ND

    rows = "".join(
        f"<tr><td>{'COP' if b['curve'] == 'cop' else 'UVR'} {b['tenor']}a</td><td>{f(b.get('par_yield'))} %</td>"
        f"<td>{f(b.get('modified'))}</td><td>{f(b.get('convexity'), 1)}</td><td>{f(b.get('dv01'), 4)}</td>"
        f"<td>{cr(b, '3m')}</td><td>{cr(b, '12m')}</td></tr>"
        for b in c["par_bonds"]
    )
    head = "<tr><th>Bono par (hipotético)</th><th>Tasa par</th><th>Dur. mod.</th><th>Convex.</th><th>DV01/100</th><th>C+R 3m (pb)</th><th>C+R 12m (pb)</th></tr>"
    return f"<table>{head}{rows}</table>"


def _scenario_table(c: dict) -> str:
    tenors = ("1", "5", "10")
    rows = "".join(
        f"<tr><td>{escape(str(s['label']))}</td>"
        + "".join(f"<td>{f((s.get('price_change_pct') or {}).get(t))}</td>" for t in tenors)
        + "</tr>"
        for s in c["scenarios"]
    )
    head = "<tr><th>Choque (curva en pesos)</th><th>Precio 1a (%)</th><th>Precio 5a (%)</th><th>Precio 10a (%)</th></tr>"
    return f"<table>{head}{rows}</table>"


def _events_table(c: dict, today_note: int | None) -> str:
    if not c["events"]:
        return "<p>Sin eventos próximos en el calendario cargado.</p>"
    rows = "".join(
        f"<tr><td class='l'>{escape(str(e.get('date')))}</td><td class='l'>{escape(str(e.get('kind')))}</td>"
        f"<td class='l'>{escape(str(e.get('label')))}</td></tr>"
        for e in c["events"]
    )
    return f"<table><tr><th class='l'>Fecha</th><th class='l'>Tipo</th><th class='l'>Evento</th></tr>{rows}</table>"


def _forecast_block(c: dict) -> str:
    fc, sc = c["forecasts"]["forecasts"], c["forecasts"]["scoring"]
    if not fc:
        return "<p>Sin pronósticos registrados.</p>"
    rows = []
    for p in fc:
        probs = "; ".join(
            f"{escape(o)} {pr * 100:.0f} %"
            for o, pr in zip(p["outcomes"], p["probabilities"], strict=True)
        )
        rows.append(
            f"<tr><td class='l'>{escape(p['question'])}</td><td class='l'>{probs}</td><td>{escape(p['resolves_on'])}</td>"
            f"<td class='l'>{escape(p['status'])}</td><td class='l'>{escape(str(p['outcome'] or '-'))}</td>"
            f"<td>{f(p['brier'], 3)}</td></tr>"
        )
    head = "<tr><th class='l'>Pregunta</th><th class='l'>Probabilidades (propias)</th><th>Vence</th><th class='l'>Estado</th><th class='l'>Resultado</th><th>Brier</th></tr>"
    if sc["n_resolved"]:
        summary = (
            f"Resueltos: {sc['n_resolved']}. Brier medio {f(sc['mean_brier'], 3)} (rango 0 a 2; "
            f"referencia con probabilidades uniformes {f(sc['baseline_uniform_brier'], 3)}). "
            f"{escape(sc.get('calibration_reason') or '')}"
        )
    else:
        summary = "Aún no hay pronósticos resueltos: no hay puntaje que mostrar."
    return f"<table>{head}{''.join(rows)}</table><p class='small'>{summary}</p>"


def _sources_block(c: dict) -> str:
    items = "".join(f"<li>{escape(a)}</li>" for a in c["sources"]["attribution"])
    rows = "".join(
        f"<tr><td class='l'>{escape(i['series'])}</td><td class='l'><a href=\"{escape(i['source_url'], quote=True)}\">{escape(i['source_url'])}</a></td>"
        f"<td>{escape(str(i['last_observed_on']))}</td><td class='l mono' title=\"{escape(i['raw_sha256'], quote=True)}\">{escape(i['raw_sha256'][:16])}</td></tr>"
        for i in c["sources"]["inputs"]
    )
    head = "<tr><th class='l'>Serie</th><th class='l'>Fuente</th><th>Último dato</th><th class='l'>Archivo (sha256)</th></tr>"
    return f"<ul>{items}</ul><table class='small'>{head}{rows}</table>"


def stamp_texts(c: dict) -> list[tuple[str, bool]]:
    s = c["stamps"]
    out = []
    if s["draft"]:
        out.append((DRAFT_TEXT, True))
    if s["stale"]:
        out.append((stale_text(s["stale_business_days"]), True))
    if not s["conventions_verified"]:
        out.append(("Convenciones sin verificar", False))
    return out


def render_page(c: dict, instance_id: str) -> str:
    stamps = "".join(
        f'<span class="stamp{"" if strong else " soft"}">{escape(t)}</span>'
        for t, strong in stamp_texts(c)
    )
    note = (
        f"<p class='small'>Revisión de reutilización de datos de Banco de la República: {escape(c['stamps']['publication_note'])}</p>"
        if c["stamps"]["draft"]
        else ""
    )
    limits = "".join(f"<li>{escape(t)}</li>" for t in c["limits"])
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(c["title"])} {escape(c["as_of"])}</title><style>{CSS}</style></head><body>
<header><h1>{escape(c["title"])}</h1>
<p class="sub">Datos al {escape(c["as_of"])}. Análisis educativo, no asesoría de inversión.</p>
<div class="stamps">{stamps}</div>{note}</header>
<section><h2>Curva cero cupón: hoy frente a 1 semana, 1 mes y 1 año</h2>
<div class="grid"><div>{_curve_chart(c, "cop", title="Pesos (COP)")}</div><div>{_curve_chart(c, "uvr", title="UVR")}</div></div></section>
<section><h2>Curva y política</h2>{_metric_rows(c, SECTIONS["curva"])}</section>
<section><h2>Forwards implícitos (pesos)</h2>{_metric_rows(c, SECTIONS["forwards"])}</section>
<section><h2>Percentiles</h2>{_percentile_chart(c, width=560)}</section>
<section><h2>Inflación implícita y tasa real de política</h2>{_metric_rows(c, SECTIONS["inflacion"])}
<div class="grid"><div>{_time_chart(c)}</div><div><p class="small">La inflación implícita es la diferencia de Fisher entre la curva en pesos y la UVR al mismo plazo. La tasa real ex ante usa la inflación implícita a 1 año; la ex post usa el IPC anual publicado.</p></div></div></section>
<section><h2>Riesgo, carry y roll de bonos par hipotéticos <span class="tag">modelo</span></h2>{_par_table(c)}</section>
<section><h2>Sensibilidad a choques de curva <span class="tag">modelo</span></h2>{_scenario_table(c)}</section>
<section><h2>Próximos eventos</h2>{_events_table(c, c["stamps"]["stale_business_days"])}</section>
<section><h2>Pronósticos propios</h2>{_forecast_block(c)}</section>
<section><h2>Qué no dice este monitor</h2><ul>{limits}</ul></section>
<section><h2>Fuentes y construcción</h2>{_sources_block(c)}
<p class="small mono">análisis sellado {escape(c["analytics_build_id"])} · instancia {escape(instance_id)}</p></section>
<footer>{escape(c["disclaimer"])} Sin recomendaciones, sin órdenes, sin operación en vivo.</footer>
</body></html>
"""


# ---------------------------------------------------------------------------- card


def render_card(c: dict, instance_id: str) -> str:
    w, h = 1200, 627
    m = {x["id"]: x for x in c["metrics"]}
    body = [svg.rect(0, 0, w, h, fill="#ffffff"), svg.rect(0, 0, w, 8, fill=svg.SERIES[0])]
    body.append(svg.text(30, 52, "TES Colombia: curva cero cupón", size=32, weight="bold"))
    body.append(
        svg.text(
            30,
            82,
            f"Datos al {c['as_of']} · Banco de la República y DANE · cálculos propios",
            size=16,
            fill=svg.MUTED,
        )
    )
    x = 30
    for t, _ in stamp_texts(c)[:2]:
        width = 13 * len(t) + 24
        body.append(svg.rect(x, 98, width, 34, stroke="#7a1f1f", width=2.5))
        body.append(
            svg.text(x + width / 2, 122, t, size=19, weight="bold", anchor="middle", fill="#7a1f1f")
        )
        x += width + 12
    chart = _curve_chart(
        c,
        "cop",
        width=500,
        height=310,
        only=("today", "1y"),
        title="Curva en pesos: hoy frente a hace 1 año",
        standalone=False,
    )
    body.append(f'<g transform="translate(30 148) scale(1.2)">{chart}</g>')
    rows = [
        (
            CARD_LABELS[i],
            f(m[i]["value"]) if i in m else ND,
            signed(m[i]["change_1m"], "pb") if i in m else ND,
            f"p{pctl(m[i]['pctile_1y'])}" if i in m else ND,
        )
        for i in CARD_IDS
    ]
    body.append(
        svg.text(680, 166, "Cifras clave (percentil frente al último año)", size=18, weight="bold")
    )
    body.append(
        svg.table_fragment(
            ["Métrica", "Valor", "Δ 1 mes", "Pct"],
            rows,
            [255, 75, 95, 65],
            x=680,
            y=180,
            row_height=46,
            size=17,
        )
    )
    body.append(
        svg.text(
            680, 480, "Δ en puntos básicos; p = percentil entre 0 y 100.", size=13, fill=svg.MUTED
        )
    )
    src = "Fuente: Banco de la República (curva cero cupón TES), consultado según la fecha de los datos; DANE (IPC). Cálculos propios; no son cierres negociados."
    body.append(svg.line(30, 540, w - 30, 540, stroke=svg.AXIS))
    body.append(svg.text(30, 566, src, size=13))
    body.append(
        svg.text(
            30,
            590,
            f"{c['disclaimer']} Convenciones sin verificar."
            if not c["stamps"]["conventions_verified"]
            else c["disclaimer"],
            size=13,
            fill=svg.MUTED,
        )
    )
    body.append(
        svg.text(
            30,
            612,
            f"análisis {c['analytics_build_id']} · instancia {instance_id}",
            size=11,
            fill=svg.MUTED,
        )
    )
    return svg._svg(w, h, f"Tarjeta TES {c['as_of']}", body, standalone=True)
