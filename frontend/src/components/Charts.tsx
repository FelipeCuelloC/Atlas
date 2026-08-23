import { useId } from "react";

export interface ChartPoint {
  x: string;
  y: number;
}

export interface ChartSeries {
  name: string;
  color: string;
  points: ChartPoint[];
}

function minMax(series: ChartSeries[]): { min: number; max: number } {
  let min = Number.POSITIVE_INFINITY;
  let max = Number.NEGATIVE_INFINITY;
  for (const item of series) {
    for (const point of item.points) {
      if (Number.isFinite(point.y)) {
        min = Math.min(min, point.y);
        max = Math.max(max, point.y);
      }
    }
  }
  if (!Number.isFinite(min) || !Number.isFinite(max)) return { min: 0, max: 1 };
  if (min === max) return { min: min - 1, max: max + 1 };
  return { min, max };
}

function pathFor(points: ChartPoint[], min: number, max: number): string {
  if (!points.length) return "";
  return points
    .map((point, index) => {
      const x = points.length === 1 ? 50 : (index / (points.length - 1)) * 100;
      const y = 94 - ((point.y - min) / (max - min)) * 84;
      return `${index === 0 ? "M" : "L"}${x.toFixed(2)},${y.toFixed(2)}`;
    })
    .join(" ");
}

export function LineChart({
  series,
  height = 240,
  formatValue = (value) => value.toFixed(1),
}: {
  series: ChartSeries[];
  height?: number;
  formatValue?: (value: number) => string;
}) {
  const gradientId = useId().replace(/:/g, "");
  const range = minMax(series);
  const first = series[0]?.points[0]?.x;
  const last = series[0]?.points.at(-1)?.x;

  return (
    <div className="chart-wrap">
      <div className="chart-legend">
        {series.map((item) => (
          <span key={item.name}><i style={{ background: item.color }} />{item.name}</span>
        ))}
      </div>
      <svg
        className="line-chart"
        viewBox="0 0 100 100"
        preserveAspectRatio="none"
        style={{ height }}
        role="img"
        aria-label={`Gráfico desde ${first ?? "sin fecha"} hasta ${last ?? "sin fecha"}`}
      >
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor={series[0]?.color ?? "#5adcb2"} stopOpacity=".28" />
            <stop offset="1" stopColor={series[0]?.color ?? "#5adcb2"} stopOpacity="0" />
          </linearGradient>
        </defs>
        {[10, 31, 52, 73, 94].map((y) => <line key={y} x1="0" x2="100" y1={y} y2={y} className="chart-grid" />)}
        {series[0]?.points.length ? (
          <path d={`${pathFor(series[0].points, range.min, range.max)} L100,100 L0,100 Z`} fill={`url(#${gradientId})`} />
        ) : null}
        {series.map((item) => (
          <path key={item.name} d={pathFor(item.points, range.min, range.max)} stroke={item.color} className="chart-line" />
        ))}
      </svg>
      <div className="chart-axis">
        <span>{first}</span>
        <span>{formatValue(range.max)} máx.</span>
        <span>{last}</span>
      </div>
    </div>
  );
}

export function WeightBars({
  items,
}: {
  items: { label: string; value: number; score?: number }[];
}) {
  const max = Math.max(...items.map((item) => item.value), 0.01);
  return (
    <div className="weight-bars">
      {items.map((item, index) => (
        <div className="weight-row" key={item.label}>
          <span className="weight-rank">0{index + 1}</span>
          <strong>{item.label}</strong>
          <div className="weight-track"><i style={{ width: `${(item.value / max) * 100}%` }} /></div>
          <span>{(item.value * 100).toFixed(1)}%</span>
        </div>
      ))}
    </div>
  );
}
