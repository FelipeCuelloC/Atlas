from __future__ import annotations

import html
import json
from pathlib import Path

import polars as pl


def _equity_polyline(equity: list[float]) -> str:
    if not equity:
        return ""
    width, height, padding = 960.0, 280.0, 18.0
    minimum, maximum = min(equity), max(equity)
    spread = maximum - minimum or 1.0
    denominator = max(len(equity) - 1, 1)
    points = []
    for index, value in enumerate(equity):
        x = padding + index * (width - padding * 2) / denominator
        y = height - padding - (value - minimum) * (height - padding * 2) / spread
        points.append(f"{x:.2f},{y:.2f}")
    return " ".join(points)


def write_report(
    output_dir: Path,
    *,
    run_id: str,
    summary: dict[str, object],
    quality: dict[str, object],
    equity: pl.DataFrame,
    signals: pl.DataFrame,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=False)
    equity.write_csv(output_dir / "equity.csv")
    signals.write_csv(output_dir / "signals.csv")
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8"
    )
    points = _equity_polyline(equity.get_column("equity").to_list())
    cards = "".join(
        f"<article><span>{html.escape(label)}</span><strong>{html.escape(str(value))}</strong></article>"
        for label, value in (
            ("Retorno total", f"{float(summary['total_return']):.2%}"),
            ("Sharpe", f"{float(summary['sharpe']):.2f}"),
            ("Máx. caída", f"{float(summary['max_drawdown']):.2%}"),
            ("Costo total", f"{float(summary['total_cost']):.4%}"),
        )
    )
    document = f"""<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Atlas · {html.escape(run_id)}</title>
  <style>
    :root {{ color-scheme: dark; font-family: Inter, ui-sans-serif, system-ui, sans-serif; }}
    body {{ margin: 0; background: #07111f; color: #e6edf7; }}
    main {{ max-width: 1060px; margin: auto; padding: 48px 24px 80px; }}
    .eyebrow {{ color: #58d6b2; letter-spacing: .18em; font-size: 12px; font-weight: 700; }}
    h1 {{ font-size: clamp(36px, 6vw, 68px); margin: 8px 0; }}
    .subtitle {{ color: #9fb0c8; max-width: 760px; line-height: 1.6; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit,minmax(190px,1fr)); gap: 14px; margin: 34px 0; }}
    article, section {{ background: #0d1b2d; border: 1px solid #1f3853; border-radius: 16px; }}
    article {{ padding: 18px; }} article span {{ display:block; color:#8fa4be; font-size:13px; }}
    article strong {{ display:block; margin-top:8px; font-size:27px; }}
    section {{ padding: 22px; margin-top: 18px; }}
    svg {{ width: 100%; height: auto; background: linear-gradient(180deg,#10243a,#0b1727); border-radius: 12px; }}
    polyline {{ fill:none; stroke:#58d6b2; stroke-width:3; vector-effect:non-scaling-stroke; }}
    pre {{ color:#c8d4e5; overflow:auto; white-space:pre-wrap; }}
    .warning {{ color:#ffcf70; }}
  </style>
</head>
<body><main>
  <div class="eyebrow">ATLAS · JORNADA 1</div>
  <h1>Laboratorio reproducible</h1>
  <p class="subtitle">Simulación de momentum con señal rezagada y costos. Datos sintéticos,
  creados exclusivamente para validar la arquitectura.</p>
  <div class="grid">{cards}</div>
  <section><h2>Curva de capital</h2><svg viewBox="0 0 960 280" role="img" aria-label="Curva de capital">
    <polyline points="{points}" /></svg></section>
  <section><h2>Calidad de datos</h2><pre>{html.escape(json.dumps(quality, indent=2, sort_keys=True))}</pre></section>
  <section><h2>Trazabilidad</h2><pre>{html.escape(json.dumps(summary, indent=2, sort_keys=True))}</pre></section>
  <p class="warning">No es asesoría financiera. Este informe no usa precios reales ni habilita operaciones.</p>
</main></body></html>"""
    report_path = output_dir / "report.html"
    report_path.write_text(document, encoding="utf-8")
    return report_path
