import { useEffect, useState } from "react";
import type { Dispatch, SetStateAction } from "react";
import { atlasApi } from "../api";
import { ExactTag } from "../components/TesParts";
import { isNumber, num, tone } from "../format";
import { useApi } from "../hooks";
import type { ApiState } from "../hooks";
import { bondParams, curvePrice } from "../tesLogic";
import type { BondForm } from "../tesLogic";
import type { TesCarryRoll, TesParBond, TesSnapshot } from "../tesTypes";
import { Loadable, Panel } from "../ui";

const n4 = (value: number | null | undefined) => (isNumber(value) ? num(value, 4) : "—");

function Signed({ value, digits = 2, suffix = "" }: { value: number | null | undefined; digits?: number; suffix?: string }) {
  if (!isNumber(value)) return <span className="dim">—</span>;
  return <span className={tone(value)}>{value > 0 ? "+" : ""}{num(value, digits)}{suffix}</span>;
}

function Calculator({ snapshot, form, setForm }: { snapshot: TesSnapshot | null; form: BondForm; setForm: Dispatch<SetStateAction<BondForm>> }) {
  const [pending, setPending] = useState(bondParams(form));
  useEffect(() => {
    const timer = window.setTimeout(() => setPending(bondParams(form)), 350);
    return () => window.clearTimeout(timer);
  }, [form]);
  const params = pending;
  const state = useApi((signal) => atlasApi.tesBond(params!, signal), JSON.stringify(params), 0, params !== null);
  const set = (patch: Partial<BondForm>) => setForm((current) => ({ ...current, ...patch }));
  const bond = state.data;
  const verified = bond ? bond.conventions_verified : snapshot?.conventions.verified;
  const fromCurve = bond?.from_curve ? curvePrice(bond.from_curve.price) : null;

  return <div className="grid two-grid">
    <Panel title="Calculadora de bono" aside={bond ? <ExactTag value={bond.exactness} /> : null}>
      <div className="form-grid">
        <label>Cupón (% anual)<input inputMode="decimal" value={form.coupon} onChange={(event) => set({ coupon: event.target.value })} /></label>
        <label>Años al vencimiento<input inputMode="decimal" value={form.years} onChange={(event) => set({ years: event.target.value })} /></label>
        <label>Cupones por año
          <select value={form.frequency} onChange={(event) => set({ frequency: Number(event.target.value) === 2 ? 2 : 1 })}><option value={1}>1 (anual)</option><option value={2}>2 (semestral)</option></select>
        </label>
        <label>Dato de entrada
          <select value={form.mode} onChange={(event) => set({ mode: event.target.value === "price" ? "price" : "yield", value: "" })}><option value="yield">Rendimiento (%)</option><option value="price">Precio limpio (por 100)</option></select>
        </label>
        <label>{form.mode === "yield" ? "Rendimiento (%)" : "Precio limpio"}<input inputMode="decimal" value={form.value} onChange={(event) => set({ value: event.target.value })} /></label>
      </div>
      {verified === false ? <p className="note warn">Convenciones sin verificar contra la metodología oficial: resultados exactos solo bajo la capitalización supuesta.</p> : null}
      {params === null ? <div className="empty">Completa cupón, plazo y {form.mode === "yield" ? "rendimiento" : "precio"} para calcular en el servidor.</div> : (
        <Loadable state={state}>{(data) => <>
          <table className="data tes-table"><tbody>
            <tr><td className="text">Precio sucio</td><td className="num">{n4(data.price.dirty)}</td></tr>
            <tr><td className="text">Precio limpio</td><td className="num">{n4(data.price.clean)}</td></tr>
            <tr><td className="text">Cupón corrido</td><td className="num">{n4(data.price.accrued)}</td></tr>
            <tr><td className="text">Rendimiento (%)</td><td className="num">{n4(data.yield)}</td></tr>
            <tr><td className="text">Duración de Macaulay (años)</td><td className="num">{n4(data.risk.macaulay)}</td></tr>
            <tr><td className="text">Duración modificada</td><td className="num">{n4(data.risk.modified)}</td></tr>
            <tr><td className="text">Convexidad</td><td className="num">{n4(data.risk.convexity)}</td></tr>
            <tr><td className="text">DV01 (por 100 de nominal y 1 pb)</td><td className="num">{num(data.risk.dv01, 5)}</td></tr>
            <tr><td className="text">Precio con la curva Banrep <span className="tag">modelo</span></td>
              <td className="num">{fromCurve ? `${n4(fromCurve.clean ?? fromCurve.dirty)}${fromCurve.dirty !== null && fromCurve.clean === null ? " (sucio)" : ""}` : "—"}</td></tr>
            <tr><td className="text">Rendimiento con la curva Banrep (%) <span className="tag">modelo</span></td><td className="num">{n4(data.from_curve?.yield)}</td></tr>
          </tbody></table>
          {!data.from_curve ? <p className="note">Sin precio por curva: el plazo queda fuera del rango de la curva o no hay curva cargada.</p> : null}
        </>}</Loadable>
      )}
    </Panel>
    <Panel title="Escenarios del bono" aside={<span className="dim">Δ precio %</span>}>
      {params === null ? <div className="empty">Sin cálculo.</div> : (
        <Loadable state={state}>{(data) => data.scenarios.length ? (
          <table className="data tes-table"><thead><tr><th className="text">Escenario</th><th className="num">Δ precio</th></tr></thead>
            <tbody>{data.scenarios.map((row) => <tr key={row.id}><td className="text">{row.label}</td><td className="num"><Signed value={row.price_change_pct} suffix=" %" /></td></tr>)}</tbody></table>
        ) : <div className="empty">El servidor no devolvió escenarios.</div>}</Loadable>
      )}
    </Panel>
  </div>;
}

function carryCells(entry: TesCarryRoll | undefined) {
  return [entry?.carry_bp, entry?.roll_bp, entry?.total_bp].map((value, index) => (
    <td key={index} className="num" title={entry?.flag}><Signed value={value} digits={1} /></td>
  ));
}

function ParBonds({ snapshot, onPick }: { snapshot: TesSnapshot; onPick: (bond: TesParBond) => void }) {
  const rows = snapshot.par_bonds;
  if (!rows.length) return <div className="empty">Sin bonos par en este corte.</div>;
  return <>
    <table className="data tes-table">
      <thead><tr>
        <th className="text">Curva</th><th className="num">Plazo</th><th className="num">Rend. par %</th><th className="num">Macaulay</th><th className="num">Modif.</th><th className="num">Convex.</th><th className="num">DV01</th>
        <th className="num">Carry 3m</th><th className="num">Roll 3m</th><th className="num">Total 3m</th><th className="num">Carry 12m</th><th className="num">Roll 12m</th><th className="num">Total 12m</th><th className="text">Tipo</th>
      </tr></thead>
      <tbody>{rows.map((row) => (
        <tr key={`${row.curve}${row.tenor}`} onClick={() => onPick(row)} style={{ cursor: "pointer" }} title="Cargar en la calculadora">
          <td className="text">{row.curve.toUpperCase()}</td><td className="num">{row.tenor}a</td><td className="num">{n4(row.par_yield)}</td>
          <td className="num">{n4(row.macaulay)}</td><td className="num">{n4(row.modified)}</td><td className="num">{n4(row.convexity)}</td><td className="num">{num(row.dv01, 5)}</td>
          {carryCells(row.carry_roll?.["3m"])}{carryCells(row.carry_roll?.["12m"])}
          <td className="text"><ExactTag value={row.exactness} /></td>
        </tr>
      ))}</tbody>
    </table>
    <p className="note">Carry = ingreso por cupón devengado; roll-down = efecto de rodar por la curva interpolada, suponiendo que la curva no cambia. Cifras en pb del precio sucio inicial{rows[0]?.carry_roll_unit ? ` (${rows[0].carry_roll_unit})` : ""}. Vacío = no calculable (p. ej. vencimiento a menos de 1 año al envejecer el bono).</p>
  </>;
}

export function BondScreen({ analytics }: { analytics: ApiState<TesSnapshot> }) {
  const [form, setForm] = useState<BondForm>({ coupon: "", years: "", frequency: 1, mode: "yield", value: "" });
  const pick = (bond: TesParBond) => {
    if (!isNumber(bond.par_yield)) return;
    setForm({ coupon: String(bond.par_yield), years: String(bond.tenor), frequency: 1, mode: "yield", value: String(bond.par_yield) });
  };
  return <div className="stack">
    <Calculator snapshot={analytics.data} form={form} setForm={setForm} />
    <Panel title="Bonos par de la curva Banrep" aside={<span className="dim">clic en una fila: cargar en la calculadora</span>}>
      <Loadable state={analytics}>{(snapshot) => <ParBonds snapshot={snapshot} onPick={pick} />}</Loadable>
    </Panel>
    <Panel title="Escenarios sobre bonos par (Δ precio %)">
      <Loadable state={analytics}>{(snapshot) => {
        const tenors = [...new Set(snapshot.scenarios.flatMap((row) => Object.keys(row.price_change_pct)))].sort((a, b) => Number(a) - Number(b));
        return snapshot.scenarios.length ? (
          <table className="data tes-table"><thead><tr><th className="text">Escenario</th>{tenors.map((tenor) => <th key={tenor} className="num">{tenor}a</th>)}</tr></thead>
            <tbody>{snapshot.scenarios.map((row) => (
              <tr key={row.id}><td className="text">{row.label}</td>{tenors.map((tenor) => <td key={tenor} className="num"><Signed value={row.price_change_pct[tenor]} /></td>)}</tr>
            ))}</tbody></table>
        ) : <div className="empty">Sin escenarios en este corte.</div>;
      }}</Loadable>
    </Panel>
  </div>;
}
