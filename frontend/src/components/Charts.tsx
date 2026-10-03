export interface ChartPoint {
  x: string;
  y: number;
}

export interface ChartSeries {
  name: string;
  color: string;
  points: ChartPoint[];
}

const W = 1000;
const PAD = { top: 8, right: 62, bottom: 20, left: 6 };

function niceTicks(min: number, max: number, count = 5): number[] {
  const span = max - min || 1;
  const raw = span / count;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= raw) ?? raw;
  const ticks: number[] = [];
  for (let value = Math.ceil(min / step) * step; value <= max + step * 1e-9; value += step) ticks.push(value);
  return ticks;
}

/** Line chart with a labelled value axis; `log` suits growth-of-$1 curves spanning decades. */
export function LineChart({
  series,
  height = 260,
  formatValue = (value) => value.toFixed(1),
  log = false,
}: {
  series: ChartSeries[];
  height?: number;
  formatValue?: (value: number) => string;
  log?: boolean;
}) {
  const visible = series.filter((item) => item.points.length > 1);
  if (!visible.length) return <div className="empty">Sin serie para graficar.</div>;
  const scale = (value: number) => (log ? Math.log(Math.max(value, 1e-9)) : value);
  const all = visible.flatMap((item) => item.points.map((point) => point.y)).filter(Number.isFinite);
  const min = Math.min(...all);
  const max = Math.max(...all);
  const lo = scale(min);
  const hi = scale(max) === lo ? lo + 1 : scale(max);
  const plotW = W - PAD.left - PAD.right;
  const plotH = height - PAD.top - PAD.bottom;
  const y = (value: number) => PAD.top + plotH - ((scale(value) - lo) / (hi - lo)) * plotH;
  const longest = visible.reduce((a, b) => (b.points.length > a.points.length ? b : a));
  const dates = longest.points.map((point) => point.x);
  const start = dates[0];
  const end = dates[dates.length - 1];
  const span = Date.parse(end) - Date.parse(start) || 1;
  const x = (date: string) => PAD.left + ((Date.parse(date) - Date.parse(start)) / span) * plotW;
  const ticks = log
    ? [min, Math.exp(lo + (hi - lo) / 3), Math.exp(lo + (2 * (hi - lo)) / 3), max]
    : niceTicks(min, max, 4);
  const dateTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => dates[Math.round(f * (dates.length - 1))]);

  return (
    <div className="chart">
      <svg viewBox={`0 0 ${W} ${height}`} preserveAspectRatio="none" style={{ height }} role="img"
        aria-label={`Serie de ${start} a ${end}`}>
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(tick)} y2={y(tick)} className="grid" />
            <text x={W - PAD.right + 6} y={y(tick) + 4} className="axis">{formatValue(tick)}</text>
          </g>
        ))}
        {dateTicks.map((date, index) => (
          <text key={`${date}-${index}`} x={x(date)} y={height - 5} className="axis"
            textAnchor={index === 0 ? "start" : index === 4 ? "end" : "middle"}>{date}</text>
        ))}
        {visible.map((item) => (
          <polyline key={item.name} fill="none" stroke={item.color} strokeWidth="1.4" vectorEffect="non-scaling-stroke"
            points={item.points.filter((p) => Number.isFinite(p.y)).map((p) => `${x(p.x).toFixed(1)},${y(p.y).toFixed(1)}`).join(" ")} />
        ))}
      </svg>
      {visible.length > 1 ? (
        <div className="legend">
          {visible.map((item) => (
            <span key={item.name}><i style={{ background: item.color }} />{item.name} {formatValue(item.points[item.points.length - 1].y)}</span>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2) return null;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  const points = values.map((value, index) => `${(index / (values.length - 1)) * 80},${18 - ((value - min) / range) * 16}`).join(" ");
  const up = values[values.length - 1] >= values[0];
  return (
    <svg className="spark" viewBox="0 0 80 20" preserveAspectRatio="none" aria-hidden="true">
      <polyline fill="none" strokeWidth="1.2" className={up ? "up-stroke" : "down-stroke"} points={points} />
    </svg>
  );
}
