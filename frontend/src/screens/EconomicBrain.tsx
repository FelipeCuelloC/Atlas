import { useState } from "react";
import { atlasApi } from "../api";
import { usd } from "../format";
import { useApi } from "../hooks";
import { Loadable, Panel } from "../ui";

export function EconomicBrainPanel({ reloadKey }: { reloadKey: number }) {
  const brain = useApi(atlasApi.economicBrain, reloadKey);
  const [capital, setCapital] = useState("500");
  const amount = Number(capital);
  const valid = Number.isFinite(amount) && amount > 0;
  return <Panel className="span-2" title="Economic Brain · base instalada">
    <p className="note">Eventos definidos y horizontes crecientes. Aún faltan las fuentes con sus fechas de publicación, los modelos y su validación. No hay probabilidades en vivo disponibles.</p>
    <label>Exposición hipotética al S&amp;P 500 en USD <input type="number" min="1" step="1" value={capital} onChange={(event) => setCapital(event.target.value)} aria-label="Capital hipotético en USD" /></label>
    <p className="note">{valid ? <>Una pérdida del 20 % del capital inicial equivale a {usd(amount * .2)}. Su probabilidad sigue pendiente: la probabilidad de recesión no equivale a la de perder dinero en el índice.</> : "Introduce un capital positivo."}</p>
    <Loadable state={brain}>{(data) => <table className="data" style={{ tableLayout: "fixed", width: "100%" }}>
      <thead><tr><th className="left" style={{ width: "60%" }}>Evento verificable</th>{data.horizons_months.map((h) => <th key={h}>{h} meses</th>)}</tr></thead>
      <tbody>{data.events.map((event) => <tr key={event.event_id} title={`${event.definition}\nResolución: ${event.resolution}\n${event.reason}`}>
        <td className="left" style={{ whiteSpace: "normal", overflowWrap: "anywhere" }}>{event.question.replace("dentro de H meses", "dentro del horizonte elegido")}</td>
        {event.horizons.map((h) => <td key={h.months} className="dim">sin estimación</td>)}
      </tr>)}</tbody>
    </table>}</Loadable>
    <p className="note">La actividad, el comercio y la exposición financiera requieren pesos distintos. La red de efectos económicos y el modelo conjunto de escenarios todavía no están entrenados.</p>
  </Panel>;
}

export function EconomicBrainScreen({ reloadKey }: {reloadKey: number}) {
  return <div className="stack"><EconomicBrainPanel reloadKey={reloadKey} /></div>;
}
