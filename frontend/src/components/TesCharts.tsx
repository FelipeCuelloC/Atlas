import { useState } from "react";
import "../tes.css";
import { isNumber, num } from "../format";
import type { TesCurveKey, TesNodes, TesSnapshot } from "../tesTypes";

/** Percentil 0–100 como barra horizontal pequeña más el número. Sin color de signo: es una posición, no una dirección. */
export function PercentileBar({ value }: { value: number | null | undefined }) {
  if (!isNumber(value)) return <span className="pbar dim">—</span>;
  const clamped = Math.max(0, Math.min(100, value));
  return (
    <span className="pbar" title={`Percentil ${num(clamped, 1)}`}>
      <span className="pbar-track"><i style={{ width: `${clamped}%` }} /></span>
      <b>{num(clamped, 0)}</b>
    </span>
  );
}

const W = 1000;
const H = 300;
const PAD = { top: 10, right: 16, bottom: 22, left: 46 };
const COLORS: Record<TesCurveKey, string> = { cop: "#ffb000", uvr: "#5cc8ff" };
const OVERLAYS = [
  { key: "1w", label: "hace 1 sem", opacity: 0.85 },
  { key: "1m", label: "hace 1 mes", opacity: 0.6 },
  { key: "1y", label: "hace 1 año", opacity: 0.4 },
] as const;

function niceTicks(min: number, max: number, count = 5): number[] {
  const span = max - min || 1;
  const raw = span / count;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= raw) ?? raw;
  const ticks: number[] = [];
  for (let value = Math.ceil(min / step) * step; value <= max + step * 1e-9; value += step) ticks.push(value);
  return ticks;
}

function nodePoints(nodes: TesNodes | undefined): [number, number][] {
  if (!nodes) return [];
  return Object.entries(nodes)
    .map(([tenor, value]) => [Number(tenor), value] as [number, number | null])
    .filter((pair): pair is [number, number] => Number.isFinite(pair[0]) && isNumber(pair[1]))
    .sort((a, b) => a[0] - b[0]);
}

function curvePoints(tenors: number[], values: (number | null)[] | undefined): [number, number][] {
  if (!values) return [];
  const points: [number, number][] = [];
  tenors.forEach((tenor, index) => { const value = values[index]; if (isNumber(value)) points.push([tenor, value]); });
  return points;
}

/** Curva cero cupón: nodos publicados (marcadores), interpolación NS (punteada, «modelo») y lineal (fina). */
export function CurveChart({ snapshot }: { snapshot: TesSnapshot }) {
  const hasUvr = !!snapshot.nodes.uvr && nodePoints(snapshot.nodes.uvr).length > 0;
  const [show, setShow] = useState<"cop" | "uvr" | "both">("cop");
  const [overlay, setOverlay] = useState<Record<string, boolean>>({ "1w": false, "1m": true, "1y": false });
  const curves: TesCurveKey[] = show === "both" ? (hasUvr ? ["cop", "uvr"] : ["cop"]) : show === "uvr" && hasUvr ? ["uvr"] : ["cop"];
  const { curve } = snapshot;

  const layers = curves.map((key) => {
    const published = nodePoints(snapshot.nodes[key]);
    const ns = curvePoints(curve.tenors, key === "cop" ? curve.cop_ns : curve.uvr_ns);
    const linear = curvePoints(curve.tenors, key === "cop" ? curve.cop_linear : curve.uvr_linear);
    const past = OVERLAYS.filter((item) => overlay[item.key]).map((item) => {
      const point = curve.history?.[item.key];
      return { ...item, date: point?.date ?? "", points: nodePoints(point?.[key]) };
    }).filter((item) => item.points.length > 0);
    return { key, published, ns, linear, past };
  });

  const every = layers.flatMap((layer) => [layer.published, layer.ns, layer.linear, ...layer.past.map((p) => p.points)].flat());
  if (!every.length) return <div className="empty">Sin nodos de curva en el análisis.</div>;
  const xs = every.map((pair) => pair[0]);
  const ys = every.map((pair) => pair[1]);
  const xMin = Math.min(...xs);
  const xMax = Math.max(...xs);
  const yLo = Math.min(...ys);
  const yHi = Math.max(...ys);
  const padY = (yHi - yLo || 1) * 0.08;
  const lo = yLo - padY;
  const hi = yHi + padY;
  const px = (x: number) => PAD.left + ((x - xMin) / (xMax - xMin || 1)) * (W - PAD.left - PAD.right);
  const py = (y: number) => PAD.top + (1 - (y - lo) / (hi - lo)) * (H - PAD.top - PAD.bottom);
  const line = (points: [number, number][]) => points.map(([x, y]) => `${px(x).toFixed(1)},${py(y).toFixed(1)}`).join(" ");
  const xTicks: number[] = [];
  for (let tick = Math.ceil(xMin); tick <= xMax; tick += 1) xTicks.push(tick);

  return (
    <div className="chart">
      <div className="toolbar">
        <span className="dim">Curva</span>
        {(["cop", "uvr", "both"] as const).map((option) => (
          <button key={option} className={show === option ? "active" : ""} disabled={option !== "cop" && !hasUvr}
            onClick={() => setShow(option)}>{option === "cop" ? "COP" : option === "uvr" ? "UVR" : "Ambas"}</button>
        ))}
        <span className="spacer" />
        <span className="dim">Comparar con</span>
        {OVERLAYS.map((item) => (
          <label key={item.key}><input type="checkbox" checked={!!overlay[item.key]}
            onChange={(event) => setOverlay({ ...overlay, [item.key]: event.target.checked })} />{item.label}</label>
        ))}
      </div>
      <svg className="curve-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Curva cero cupón por plazo en años">
        {niceTicks(lo, hi, 5).map((tick) => (
          <g key={tick}>
            <line x1={PAD.left} x2={W - PAD.right} y1={py(tick)} y2={py(tick)} className="grid" />
            <text x={PAD.left - 6} y={py(tick) + 4} className="axis" textAnchor="end">{num(tick, 1)}</text>
          </g>
        ))}
        {xTicks.map((tick) => (
          <text key={tick} x={px(tick)} y={H - 6} className="axis" textAnchor="middle">{tick}a</text>
        ))}
        {layers.map((layer) => {
          const color = COLORS[layer.key];
          const last = layer.ns[layer.ns.length - 1];
          return (
            <g key={layer.key}>
              {layer.past.map((item) => (
                <g key={item.key} opacity={item.opacity}>
                  <polyline points={line(item.points)} fill="none" stroke={color} strokeWidth="1" strokeDasharray="2 3" />
                  {item.points.map(([x, y]) => (
                    <circle key={x} cx={px(x)} cy={py(y)} r="2.5" fill="none" stroke={color}><title>{`${layer.key.toUpperCase()} ${item.label} (${item.date}) · ${x}a: ${num(y, 2)} %`}</title></circle>
                  ))}
                </g>
              ))}
              <polyline points={line(layer.linear)} fill="none" stroke={color} strokeWidth="1" opacity="0.7" />
              <polyline points={line(layer.ns)} fill="none" stroke={color} strokeWidth="1.8" strokeDasharray="6 4" />
              {last ? <text x={px(last[0]) - 4} y={py(last[1]) - 8} className="label" fill={color} textAnchor="end">modelo</text> : null}
              {layer.published.map(([x, y]) => (
                <circle key={x} cx={px(x)} cy={py(y)} r="4.5" fill={color}><title>{`${layer.key.toUpperCase()} publicado · ${x}a: ${num(y, 2)} %`}</title></circle>
              ))}
            </g>
          );
        })}
      </svg>
      <div className="legend">
        {curves.map((key) => <span key={key}><i style={{ background: COLORS[key], height: 6, width: 6, borderRadius: "50%" }} />{key.toUpperCase()} nodos publicados</span>)}
        <span><i style={{ borderTop: "2px dashed var(--dim)", height: 0 }} />interpolación NS (modelo, τ = {num(curve.tau, 1)} a)</span>
        <span><i style={{ background: "var(--dim)", height: 1 }} />interpolación lineal</span>
        {layers[0]?.past.map((item) => <span key={item.key}>{item.label} {item.date}</span>)}
      </div>
    </div>
  );
}
