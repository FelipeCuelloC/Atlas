// Lógica pura de las pantallas TES (sin React ni importaciones de valores): se prueba con node:test.
import type { FixedIncomeStatus } from "./fixedIncomeTypes";
import type { TesBondParams, TesMetric, TesSnapshot, TesSummary } from "./tesTypes";

export const GROUP_ORDER: { id: TesMetric["group"]; label: string }[] = [
  { id: "curva", label: "Curva" },
  { id: "forwards", label: "Forwards" },
  { id: "inflacion", label: "Inflación implícita" },
  { id: "real", label: "Tasa real de política" },
];

export function groupMetrics(metrics: TesMetric[]): { id: TesMetric["group"]; label: string; items: TesMetric[] }[] {
  return GROUP_ORDER.map((group) => ({ ...group, items: metrics.filter((metric) => metric.group === group.id) })).filter((group) => group.items.length > 0);
}

export interface AttentionItem {
  key: string;
  level: "critical" | "warning" | "info";
  text: string;
  hint?: string;
  job?: { id: string; label: string };
}

/** Lista «Atención» calculada solo con lo que reportan el resumen, el snapshot y el estado de integridad. */
export function attentionItems(summary: TesSummary | null, snapshot: TesSnapshot | null, integrity: FixedIncomeStatus | null): AttentionItem[] {
  const items: AttentionItem[] = [];
  if (summary) {
    if (summary.stale) {
      const behind = summary.business_days_behind;
      items.push({
        key: "stale", level: "critical",
        text: `Datos atrasados${behind !== null ? ` ${behind} días hábiles` : ""}; último dato ${summary.data_date ?? "desconocido"}.`,
        hint: `Descarga el CSV de Banrep y déjalo en la carpeta de entrada (inbox). Archivos pendientes: ${summary.inbox_pending}.`,
        job: { id: "tes-update", label: "Actualizar datos" },
      });
    } else if (summary.inbox_pending > 0) {
      items.push({
        key: "inbox", level: "warning",
        text: `${summary.inbox_pending} archivo(s) pendientes en la carpeta de entrada.`,
        job: { id: "tes-update", label: "Importar" },
      });
    }
    if (!summary.conventions_verified) {
      items.push({ key: "conventions", level: "warning", text: "Convenciones sin verificar contra la metodología oficial: forwards, inflación implícita y bonos dependen de la capitalización supuesta." });
    }
    if (!summary.publication.reviewed) {
      items.push({ key: "review", level: "warning", text: "Publicación sin revisar: el monitor se marca como BORRADOR y la exportación no es pública." });
    }
  }
  if (snapshot && !summary) {
    if (!snapshot.conventions.verified) items.push({ key: "conventions", level: "warning", text: "Convenciones sin verificar contra la metodología oficial." });
  }
  if (integrity) {
    for (const source of integrity.sources) {
      if (source.last_error) items.push({ key: `src:${source.source_id}`, level: "warning", text: `Fuente ${source.label}: ${source.last_error}` });
      else if (source.status === "restricted") items.push({ key: `src:${source.source_id}`, level: "warning", text: `Fuente ${source.label}: permiso pendiente.` });
    }
    for (const row of integrity.series) {
      if (row.freshness === "age_alert") items.push({ key: `age:${row.series}`, level: "warning", text: `Serie ${row.series}: atraso de ${row.age_days ?? "?"} días.` });
      else if (row.continuity.status !== "calendar_unverified" && row.continuity.missing_count > 0) {
        items.push({ key: `gap:${row.series}`, level: "warning", text: `Serie ${row.series}: ${row.continuity.missing_count} periodos sin datos en el rango.` });
      }
    }
  }
  return items;
}

const EVENT_KINDS: Record<string, string> = {
  policy_decision: "Decisión de tasa", minutes_release: "Minutas", ipc_release: "IPC",
};
export const eventKind = (kind: string): string => EVENT_KINDS[kind] ?? kind.replaceAll("_", " ");
export const DIRECTION_TEXT: Record<string, string> = { hike: "alza", cut: "recorte", all: "todos" };

export type RangeKey = "1A" | "5A" | "Máx";
export const RANGES: RangeKey[] = ["1A", "5A", "Máx"];

/** Fecha ISO de corte para un rango, contada hacia atrás desde la última fecha de la serie. */
export function rangeCutoff(last: string, range: RangeKey): string {
  if (range === "Máx") return "";
  const years = range === "1A" ? 1 : 5;
  const date = new Date(`${last.slice(0, 10)}T00:00:00Z`);
  date.setUTCFullYear(date.getUTCFullYear() - years);
  return date.toISOString().slice(0, 10);
}

export function windowPoints(dates: string[], values: (number | null)[] | undefined, range: RangeKey): { x: string; y: number }[] {
  if (!values || !dates.length) return [];
  const cutoff = rangeCutoff(dates[dates.length - 1], range);
  const points: { x: string; y: number }[] = [];
  for (let index = 0; index < dates.length; index += 1) {
    const value = values[index];
    if (typeof value === "number" && Number.isFinite(value) && dates[index] >= cutoff) points.push({ x: dates[index], y: value });
  }
  return points;
}

export function parseDecimal(text: string): number | null {
  const clean = text.trim().replace(",", ".");
  if (!clean || !/^-?\d*\.?\d+$/.test(clean)) return null;
  const value = Number(clean);
  return Number.isFinite(value) ? value : null;
}

export interface BondForm { coupon: string; years: string; frequency: 1 | 2; mode: "yield" | "price"; value: string }

/** Parámetros válidos para /api/tes/bond, o null si falta algo. No calcula nada financiero. */
export function bondParams(form: BondForm): TesBondParams | null {
  const coupon = parseDecimal(form.coupon);
  const years = parseDecimal(form.years);
  const value = parseDecimal(form.value);
  if (coupon === null || years === null || value === null || coupon < 0 || years <= 0) return null;
  if (form.mode === "price" && value <= 0) return null;
  return { coupon, maturity_years: years, frequency: form.frequency, ...(form.mode === "yield" ? { yield: value } : { price: value }) };
}

/** Precio por curva: el contrato lo llama `price` y puede venir como número o como {dirty, clean, accrued}. */
export function curvePrice(value: unknown): { clean: number | null; dirty: number | null } {
  if (typeof value === "number") return { clean: value, dirty: null };
  if (value && typeof value === "object") {
    const record = value as Record<string, unknown>;
    const pick = (key: string) => (typeof record[key] === "number" ? (record[key] as number) : null);
    return { clean: pick("clean"), dirty: pick("dirty") };
  }
  return { clean: null, dirty: null };
}
