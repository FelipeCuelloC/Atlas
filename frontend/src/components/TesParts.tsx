import { Fragment, useState } from "react";
import "../tes.css";
import { atlasApi } from "../api";
import { isNumber, num, tone } from "../format";
import { useApi } from "../hooks";
import { RANGES, groupMetrics, windowPoints } from "../tesLogic";
import type { RangeKey } from "../tesLogic";
import type { TesExactness, TesMetric } from "../tesTypes";
import { Loadable, Panel } from "../ui";
import { LineChart } from "./Charts";
import { PercentileBar } from "./TesCharts";

const EXACT_TEXT: Record<TesExactness, string> = { published: "publicada", exact: "exacta", model: "modelo" };

export function ExactTag({ value }: { value: string | undefined }) {
  if (!value) return <span className="dim">—</span>;
  return <span className="tag" title="publicada: dato de la fuente · exacta: aritmética sobre datos publicados · modelo: depende de interpolación o supuestos">{EXACT_TEXT[value as TesExactness] ?? value}</span>;
}

export function unitSuffix(unit: string): string {
  return unit === "bp" ? " pb" : unit === "pct" ? " %" : "";
}

export function formatMetric(metric: TesMetric): string {
  return isNumber(metric.value) ? `${num(metric.value, metric.unit === "bp" ? 0 : 2)}${unitSuffix(metric.unit)}` : "—";
}

/** Cambio en puntos básicos con signo; verde/rojo solo por el signo. */
export function Change({ value }: { value: number | null | undefined }) {
  if (!isNumber(value)) return <span className="dim">—</span>;
  return <span className={tone(value)}>{value > 0 ? "+" : ""}{num(value, 0)}</span>;
}

/** Tabla de métricas del snapshot, agrupada. Tolera valores nulos. */
export function MetricsTable({ metrics, grouped = true }: { metrics: TesMetric[]; grouped?: boolean }) {
  const groups = grouped ? groupMetrics(metrics) : [{ id: "curva" as const, label: "", items: metrics }];
  return (
    <div className="table-wrap">
      <table className="data tes-table">
        <thead><tr>
          <th className="text">Métrica</th><th className="num">Valor</th>
          <th className="num">Δ 1s (pb)</th><th className="num">Δ 1m (pb)</th><th className="num">Δ 1a (pb)</th>
          <th className="num">Pctl 1a</th><th className="num">Pctl 5a</th><th className="num">Pctl total</th>
          <th className="text">Tipo</th><th className="num">n</th>
        </tr></thead>
        <tbody>
          {groups.map((group) => (
            <Fragment key={group.id}>
              {grouped ? <tr className="group-row"><td colSpan={10}>{group.label}</td></tr> : null}
              {group.items.map((metric) => (
                <tr key={metric.id}>
                  <td className="text">{metric.label}</td>
                  <td className="num">{formatMetric(metric)}</td>
                  <td className="num"><Change value={metric.change_1w} /></td>
                  <td className="num"><Change value={metric.change_1m} /></td>
                  <td className="num"><Change value={metric.change_1y} /></td>
                  <td className="num"><PercentileBar value={metric.pctile_1y} /></td>
                  <td className="num"><PercentileBar value={metric.pctile_5y} /></td>
                  <td className="num"><PercentileBar value={metric.pctile_all} /></td>
                  <td className="text"><ExactTag value={metric.exactness} /></td>
                  <td className="num">{isNumber(metric.n_all) ? metric.n_all.toLocaleString("es-CO") : "—"}</td>
                </tr>
              ))}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const SERIES_COLORS = ["#ffb000", "#5cc8ff", "#c792ea", "#dcdcdc", "#e8a0bf", "#8fd3c0"];

export interface SeriesPreset { label: string; ids: string[] }

/** Serie de tiempo multi-métrica con selector y rangos 1A / 5A / Máx, alimentada por /api/tes/series. */
export function SeriesPanel({ title, pool, presets, extraIds = [] }: {
  title: string;
  pool: TesMetric[];
  presets: SeriesPreset[];
  /** Series sin fila en `metrics` (p. ej. policy_rate): se pueden pedir pero no aparecen como chip. */
  extraIds?: string[];
}) {
  const [selected, setSelected] = useState<string[]>(presets[0]?.ids ?? []);
  const [range, setRange] = useState<RangeKey>("5A");
  const state = useApi((signal) => atlasApi.tesSeries(selected, signal), selected.join(","), 0, selected.length > 0);
  const labels = new Map<string, TesMetric>(pool.map((metric) => [metric.id, metric]));
  const units = new Set(selected.map((id) => labels.get(id)?.unit).filter(Boolean));
  const unit = (selected.map((id) => labels.get(id)?.unit).find(Boolean) ?? "pct") as string;
  const toggle = (id: string) => setSelected((current) => current.includes(id) ? current.filter((item) => item !== id) : [...current, id]);
  return (
    <Panel title={title} aside={<>{RANGES.map((key) => <button key={key} className={range === key ? "active" : ""} onClick={() => setRange(key)}>{key}</button>)}</>}>
      <div className="toolbar">
        {presets.map((preset) => (
          <button key={preset.label} className={preset.ids.join() === selected.join() ? "active" : ""} onClick={() => setSelected(preset.ids)}>{preset.label}</button>
        ))}
        <span className="spacer" />
        {pool.map((metric) => (
          <label key={metric.id} title={metric.label}><input type="checkbox" checked={selected.includes(metric.id)} onChange={() => toggle(metric.id)} />{metric.id}</label>
        ))}
        {extraIds.map((id) => (
          <label key={id}><input type="checkbox" checked={selected.includes(id)} onChange={() => toggle(id)} />{id}</label>
        ))}
      </div>
      {units.size > 1 ? <p className="note warn">Series con unidades distintas (% y pb) en un mismo eje.</p> : null}
      {selected.length === 0 ? <div className="empty">Elige al menos una serie.</div> : (
        <Loadable state={state}>{(data) => (
          <LineChart height={240}
            formatValue={(value) => unit === "bp" ? `${num(value, 0)} pb` : `${num(value, 2)} %`}
            series={selected.map((id, index) => ({
              name: labels.get(id)?.id ?? id, color: SERIES_COLORS[index % SERIES_COLORS.length],
              points: windowPoints(data.dates, data.series[id], range),
            }))} />
        )}</Loadable>
      )}
    </Panel>
  );
}

/** Texto copiable (órdenes de consola). */
export function CopyLine({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    try {
      void navigator.clipboard.writeText(text).then(() => setCopied(true), () => setCopied(false));
    } catch {
      setCopied(false);
    }
  };
  return <div className="copy-line"><code>{text}</code><button onClick={copy}>{copied ? "Copiado" : "Copiar"}</button></div>;
}
