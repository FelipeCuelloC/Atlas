const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})/;
const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

export function isNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

export function num(value: unknown, digits = 2): string {
  return isNumber(value)
    ? value.toLocaleString("es-CO", { minimumFractionDigits: digits, maximumFractionDigits: digits })
    : "—";
}

export function pct(value: unknown, digits = 1, signed = false): string {
  if (!isNumber(value)) return "—";
  const text = `${(value * 100).toFixed(digits).replace(".", ",")}%`;
  return signed && value > 0 ? `+${text}` : text;
}

export function usd(value: unknown): string {
  if (!isNumber(value)) return "—";
  const abs = Math.abs(value);
  if (abs >= 1e9) return `$${(value / 1e9).toFixed(1)}B`;
  if (abs >= 1e6) return `$${(value / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `$${(value / 1e3).toFixed(0)}k`;
  return `$${value.toFixed(0)}`;
}

export function compact(value: unknown): string {
  if (!isNumber(value)) return "—";
  const abs = Math.abs(value);
  if (abs >= 1e9) return `${(value / 1e9).toFixed(1)}B`;
  if (abs >= 1e6) return `${(value / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `${(value / 1e3).toFixed(0)}k`;
  return value.toFixed(0);
}

/** 2026-10-01 → 01-oct-26. Works on dates and timestamps without touching time zones. */
export function day(value: unknown): string {
  if (typeof value !== "string") return "—";
  const match = ISO_DATE.exec(value);
  if (!match) return value;
  return `${match[3]}-${MONTHS[Number(match[2]) - 1]}-${match[1].slice(2)}`;
}

/** Timestamp → local "03-oct 18:30". */
export function stamp(value: unknown): string {
  if (typeof value !== "string") return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const two = (n: number) => String(n).padStart(2, "0");
  return `${two(date.getDate())}-${MONTHS[date.getMonth()]} ${two(date.getHours())}:${two(date.getMinutes())}`;
}

export function ago(value: unknown, now = Date.now()): string {
  if (typeof value !== "string") return "—";
  const seconds = Math.round((now - new Date(value).getTime()) / 1000);
  if (!Number.isFinite(seconds)) return "—";
  if (seconds < 0) {
    const ahead = -seconds;
    if (ahead < 3600) return `en ${Math.round(ahead / 60)} min`;
    if (ahead < 86400) return `en ${Math.round(ahead / 3600)} h`;
    return `en ${Math.round(ahead / 86400)} d`;
  }
  if (seconds < 90) return "hace un momento";
  if (seconds < 3600) return `hace ${Math.round(seconds / 60)} min`;
  if (seconds < 86400) return `hace ${Math.round(seconds / 3600)} h`;
  return `hace ${Math.round(seconds / 86400)} d`;
}

export function duration(seconds: unknown): string {
  if (!isNumber(seconds)) return "—";
  const two = (n: number) => String(n).padStart(2, "0");
  return `${two(Math.floor(seconds / 60))}:${two(Math.floor(seconds % 60))}`;
}

export function tone(value: unknown): string {
  if (!isNumber(value) || value === 0) return "";
  return value > 0 ? "up" : "down";
}

export function words(value: unknown): string {
  return typeof value === "string" && value ? value.replaceAll("_", " ") : "—";
}
