import { MetricsTable, SeriesPanel } from "../components/TesParts";
import { day, isNumber, num } from "../format";
import type { ApiState } from "../hooks";
import type { TesSnapshot } from "../tesTypes";
import { Facts, Loadable, Panel } from "../ui";

function coverageNote(snapshot: TesSnapshot): string {
  const count = (id: string) => snapshot.metrics.find((metric) => metric.id === id)?.n_all;
  const cop = count("cop_1y");
  const parts = snapshot.metrics.filter((metric) => metric.group === "inflacion").map((metric) => `${metric.id} n = ${isNumber(metric.n_all) ? metric.n_all.toLocaleString("es-CO") : "—"}`);
  return `La compensación solo existe donde hay curva COP y UVR del mismo plazo; la UVR tiene menos historia${isNumber(cop) ? ` (curva COP 1a: n = ${cop.toLocaleString("es-CO")})` : ""}. ${parts.join(" · ")}.`;
}

export function InflationScreen({ analytics }: { analytics: ApiState<TesSnapshot> }) {
  return <div className="stack">
    <Panel title="Compensación por inflación (no es un pronóstico)" aside={analytics.data ? <span className="mono">datos al {day(analytics.data.as_of)}</span> : null}>
      <Loadable state={analytics}>{(snapshot) => {
        const rows = snapshot.metrics.filter((metric) => metric.group === "inflacion");
        return rows.length ? <>
          <MetricsTable metrics={rows} grouped={false} />
          <p className="note">Compensación por inflación = (1 + tasa nominal COP) / (1 + tasa real UVR) − 1 en cada plazo: refleja lo que descuenta el mercado más primas, no lo que ocurrirá. {coverageNote(snapshot)}</p>
        </> : <div className="empty">Sin métricas de inflación implícita en este corte (¿falta la curva UVR?).</div>;
      }}</Loadable>
    </Panel>
    <Loadable state={analytics}>{(snapshot) => {
      const ids = new Set(snapshot.metrics.map((metric) => metric.id));
      const keep = (list: string[]) => list.filter((id) => ids.has(id));
      const bei = snapshot.metrics.filter((metric) => metric.group === "inflacion");
      const real = snapshot.metrics.filter((metric) => metric.group === "real");
      return <>
        <SeriesPanel title="Compensación por inflación en el tiempo" pool={bei}
          presets={[{ label: "1a / 5a / 10a", ids: keep(["bei_1y", "bei_5y", "bei_10y"]) }, { label: "Forward 5a5a", ids: keep(["bei_fwd_5y5y"]) }].filter((preset) => preset.ids.length > 0)} />
        <div className="grid two-grid">
          <SeriesPanel title="Tasa real de política: ex ante vs ex post" pool={real}
            presets={[{ label: "Ex ante y ex post", ids: keep(["real_policy_ex_ante", "real_policy_ex_post"]) }].filter((preset) => preset.ids.length > 0)} />
          <Panel title="IPC y tasa de política">
            <Facts rows={[
              ["IPC variación anual", isNumber(snapshot.ipc.annual_pct) ? `${num(snapshot.ipc.annual_pct, 2)} %` : "—"],
              ["IPC variación mensual", isNumber(snapshot.ipc.monthly_pct) ? `${num(snapshot.ipc.monthly_pct, 2)} %` : "—"],
              ["IPC índice (dic-2018 = 100)", `${isNumber(snapshot.ipc.index) ? num(snapshot.ipc.index, 2) : "—"} · ${day(snapshot.ipc.date)}`],
              ["Tasa de política", `${isNumber(snapshot.policy_rate.value) ? num(snapshot.policy_rate.value, 2) : "—"} % · ${day(snapshot.policy_rate.date)}`],
            ]} />
            <p className="note">Ex ante = política frente a la compensación a 1 año; ex post = política frente al IPC anual observado.</p>
          </Panel>
        </div>
      </>;
    }}</Loadable>
  </div>;
}
