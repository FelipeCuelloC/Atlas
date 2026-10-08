import { CurveChart } from "../components/TesCharts";
import { MetricsTable, SeriesPanel } from "../components/TesParts";
import type { SeriesPreset } from "../components/TesParts";
import { day, isNumber, num } from "../format";
import type { ApiState } from "../hooks";
import type { TesNodes, TesSnapshot } from "../tesTypes";
import { Loadable, Panel } from "../ui";

const pct = (value: number | null | undefined) => (isNumber(value) ? num(value, 2) : "—");

function NodesTable({ snapshot }: { snapshot: TesSnapshot }) {
  const { history } = snapshot.curve;
  const tenors = [...new Set([...Object.keys(snapshot.nodes.cop), ...Object.keys(snapshot.nodes.uvr ?? {})])].sort((a, b) => Number(a) - Number(b));
  const past = (["1w", "1m", "1y"] as const).filter((key) => history?.[key]);
  const at = (nodes: TesNodes | undefined, tenor: string) => nodes?.[tenor] ?? null;
  return (
    <table className="data tes-table">
      <thead><tr>
        <th className="text">Plazo</th><th className="num">COP %</th><th className="num">UVR %</th>
        {past.map((key) => <th key={key} className="num">COP {key} ({day(history?.[key]?.date)})</th>)}
      </tr></thead>
      <tbody>{tenors.map((tenor) => (
        <tr key={tenor}>
          <td className="text">{tenor} años</td><td className="num">{pct(at(snapshot.nodes.cop, tenor))}</td><td className="num">{pct(at(snapshot.nodes.uvr, tenor))}</td>
          {past.map((key) => <td key={key} className="num">{pct(at(history?.[key]?.cop, tenor))}</td>)}
        </tr>
      ))}</tbody>
    </table>
  );
}

function PcaTable({ snapshot }: { snapshot: TesSnapshot }) {
  const pca = snapshot.pca;
  if (!pca) return <div className="empty">Sin análisis de componentes principales en este corte.</div>;
  return <>
    <table className="data tes-table">
      <thead><tr><th className="text">Componente</th><th className="num">Varianza explicada</th>{pca.labels.map((label) => <th key={label} className="num">Carga {label}</th>)}</tr></thead>
      <tbody>{pca.explained.map((share, index) => (
        <tr key={index}>
          <td className="text">PC{index + 1}</td><td className="num">{num(share * 100, 1)} %</td>
          {pca.labels.map((label, column) => <td key={label} className="num">{isNumber(pca.loadings[index]?.[column]) ? num(pca.loadings[index][column], 3) : "—"}</td>)}
        </tr>
      ))}</tbody>
    </table>
    <p className="note">Ventana {pca.window}, n = {pca.n.toLocaleString("es-CO")}{pca.unit ? ` · ${pca.unit}` : ""}. {pca.note ?? ""}</p>
  </>;
}

export function CurveScreen({ analytics }: { analytics: ApiState<TesSnapshot> }) {
  return <div className="stack">
    <Panel title="Curva cero cupón" aside={analytics.data ? <span className="mono">datos al {day(analytics.data.as_of)}</span> : null}>
      <Loadable state={analytics}>{(snapshot) => <>
        <CurveChart snapshot={snapshot} />
        <NodesTable snapshot={snapshot} />
        {snapshot.curve.tau_sensitivity_bp ? <p className="note">
          Sensibilidad de la interpolación NS al parámetro τ (diferencia en pb frente a τ = {num(snapshot.curve.tau, 1)}):{" "}
          {Object.entries(snapshot.curve.tau_sensitivity_bp).map(([tau, value]) => `τ ${tau}: ${isNumber(value) ? num(value, 1) : "—"} pb`).join(" · ")}
        </p> : null}
      </>}</Loadable>
    </Panel>
    <Loadable state={analytics}>{(snapshot) => {
      const ids = new Set(snapshot.metrics.map((metric) => metric.id));
      const keep = (list: string[]) => list.filter((id) => ids.has(id));
      const presets: SeriesPreset[] = [
        { label: "COP 1a / 5a / 10a", ids: keep(["cop_1y", "cop_5y", "cop_10y"]) },
        { label: "UVR 1a / 5a / 10a", ids: keep(["uvr_1y", "uvr_5y", "uvr_10y"]) },
        { label: "Pendiente 10a − 1a", ids: keep(["slope_10_1"]) },
        { label: "Forward 5a5a", ids: keep(["fwd_5y5y"]) },
      ].filter((preset) => preset.ids.length > 0);
      return <>
        <SeriesPanel title="Series de tiempo" presets={presets} pool={snapshot.metrics.filter((metric) => metric.group === "curva" || metric.group === "forwards")} extraIds={["policy_rate"]} />
        <Panel title="Forwards implícitos">
          <MetricsTable metrics={snapshot.metrics.filter((metric) => metric.group === "forwards")} grouped={false} />
          <p className="note">Forward implícito de las tasas cero con capitalización efectiva anual (convención {snapshot.conventions.verified ? "verificada" : "sin verificar"}).</p>
        </Panel>
        <Panel title="Componentes principales (cambios diarios)"><PcaTable snapshot={snapshot} /></Panel>
      </>;
    }}</Loadable>
  </div>;
}
