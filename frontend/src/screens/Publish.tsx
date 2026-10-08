import { useEffect, useState } from "react";
import { atlasApi } from "../api";
import { CopyLine } from "../components/TesParts";
import { day, isNumber, num } from "../format";
import { useApi } from "../hooks";
import type { ApiState } from "../hooks";
import type { TesSummary } from "../tesTypes";
import { Facts, Flag, Loadable, Panel } from "../ui";
import { DataView } from "./Catalog";

// PowerShell: el JSON va entre comillas simples y con \" dentro para que llegue intacto.
const FORECAST_COMMAND = String.raw`.\.venv\Scripts\python.exe -m atlas_finance tes-forecast-add --question "<pregunta>" --outcomes "si,no" --probabilities "<p1>,<p2>" --resolves-on <AAAA-MM-DD> --rule-json '{\"series\":\"cop_10y\",\"op\":\">\",\"threshold\":<nivel>,\"date_rule\":\"last_on_or_before\"}'`;

/** ¿Existe el archivo? (HEAD) para ofrecer el enlace solo cuando hay PNG. */
function useExists(url: string, key: string): boolean | null {
  const [exists, setExists] = useState<boolean | null>(null);
  useEffect(() => {
    let alive = true;
    setExists(null);
    // GET, no HEAD: el servidor local solo implementa GET.
    fetch(url, { method: "GET", cache: "no-store" }).then((response) => { if (alive) setExists(response.ok); }, () => { if (alive) setExists(false); });
    return () => { alive = false; };
  }, [url, key]);
  return exists;
}

export function PublishScreen({ summary, canRun, onRun }: { summary: ApiState<TesSummary>; canRun: boolean; onRun: (jobId: string) => void }) {
  const forecasts = useApi(atlasApi.tesForecasts, "tes-forecasts");
  const monitor = summary.data?.latest_monitor ?? null;
  const pngUrl = atlasApi.tesMonitorCardPngUrl();
  const hasPng = useExists(pngUrl, monitor?.instance_id ?? "");
  const stamp = monitor ? `?i=${encodeURIComponent(monitor.instance_id)}` : "";
  return <div className="stack">
    <div className="grid two-grid">
      <Panel title="Compuerta de publicación">
        <Loadable state={summary}>{(data) => <>
          <Facts rows={[
            ["Revisión", <Flag ok={data.publication.reviewed} yes="REVISADA" no="BORRADOR" />],
            ["Revisada el", data.publication.reviewed_on ? day(data.publication.reviewed_on) : "—"],
            ["Datos al", day(data.data_date)],
            ["Convenciones verificadas", <Flag ok={data.conventions_verified} yes="SÍ" no="NO" />],
          ]} />
          {data.publication.note ? <p className="note">{data.publication.note}</p> : null}
        </>}</Loadable>
      </Panel>
      <Panel title="Último monitor">
        <Loadable state={summary}>{(data) => <>
          <Facts rows={[
            ["Datos al", data.latest_monitor ? day(data.latest_monitor.as_of) : "sin monitor"],
            ["Instancia", data.latest_monitor ? <a className="mono" href={`#/catalogo/monitor-semanal/${encodeURIComponent(data.latest_monitor.instance_id)}`}>{data.latest_monitor.instance_id.slice(0, 12)}</a> : "—"],
          ]} />
          <div className="toolbar">
            <button className="primary" disabled={!canRun} onClick={() => onRun("tes-monitor")}>Construir monitor</button>
            <button className="primary" disabled={!canRun} onClick={() => onRun("tes-export")}>Exportar para ColPulse</button>
            {monitor && hasPng ? <a href={`${pngUrl}${stamp}`} target="_blank" rel="noreferrer">Abrir PNG ↗</a> : null}
            {monitor ? <a href={`${atlasApi.tesMonitorPageUrl()}${stamp}`} target="_blank" rel="noreferrer">Abrir página ↗</a> : null}
          </div>
          <p className="note">La publicación es la exportación a ColPulse; la vista previa de abajo es privada. Atlas no publica por su cuenta.</p>
        </>}</Loadable>
      </Panel>
    </div>

    <Panel title="Vista previa del monitor">
      {monitor ? <div className="grid two-grid">
        <iframe className="preview-frame" title="Página del monitor semanal" sandbox="" src={`${atlasApi.tesMonitorPageUrl()}${stamp}`} />
        <img className="card-frame" alt="Tarjeta del monitor semanal" src={`${atlasApi.tesMonitorCardSvgUrl()}${stamp}`} />
      </div> : <div className="empty">{summary.error ?? "Aún no hay un monitor construido: usa «Construir monitor»."}</div>}
    </Panel>

    <Panel title="Pronósticos" aside={<span className="dim">solo consola: se registran antes de resolverse</span>}>
      <Loadable state={forecasts}>{(data) => <>
        {data.forecasts.length ? (
          <table className="data tes-table">
            <thead><tr><th className="text">Pregunta</th><th className="text">Resultados / probabilidades</th><th className="num">Resuelve</th><th className="text">Estado</th><th className="text">Resultado</th><th className="num">Brier</th></tr></thead>
            <tbody>{data.forecasts.map((item, index) => {
              const score = item.brier ?? item.score;
              return <tr key={item.forecast_id ?? item.id ?? index}>
                <td className="text">{item.question ?? "—"}</td>
                <td className="text">{item.outcomes?.map((outcome, at) => `${outcome} ${isNumber(item.probabilities?.[at]) ? num(item.probabilities![at] * 100, 0) + " %" : ""}`).join(" · ") ?? "—"}</td>
                <td className="num">{day(item.resolves_on)}</td><td className="text">{item.status ?? "—"}</td>
                <td className="text">{item.outcome ?? "—"}</td><td className="num">{isNumber(score) ? num(score, 3) : "—"}</td>
              </tr>;
            })}</tbody>
          </table>
        ) : <div className="empty">Sin pronósticos registrados.</div>}
        {data.scoring && Object.keys(data.scoring).length ? <details className="note"><summary>Puntaje agregado</summary><DataView value={data.scoring} /></details> : null}
      </>}</Loadable>
      <p className="note">Para registrar un pronóstico, ejecuta en la consola de Atlas:</p>
      <CopyLine text={FORECAST_COMMAND} />
    </Panel>
  </div>;
}
