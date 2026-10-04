import type { ProjectFocus } from "../projectFocus";
import { Panel } from "../ui";

export function FocusHome({ focus }: {focus: ProjectFocus}) {
  return <div className="stack">
    <Panel title="Monitor semanal de renta fija colombiana" aside={<span>Hito 0</span>}>
      <p>Atlas seguirá la curva de TES, la tasa del Banco de la República, la inflación y las subastas del Ministerio de Hacienda.</p>
      <p className="warn">Todavía no hay series TES verificadas ni un monitor publicado. La verificación de fuentes corresponde al Hito 1.</p>
      <p>El producto será una página semanal con estado de la curva, próximos eventos y pronósticos fechados, resueltos y calificados.</p>
    </Panel>
    <Panel title="Evidencia antes que funciones">
      <ol><li>Hito 0: cerrar Biblioteca, congelar módulos y fijar el alcance.</li><li>Hito 1: fuentes oficiales, procedencia y calidad de datos.</li><li>Hito 2: registro de pronósticos, Brier y monitor privado.</li><li>Hito 3: archivo público y primer monitor con tres pronósticos.</li><li>Semanas 5–8: operación semanal y decisión basada en evidencia.</li></ol>
      <p><a href="#/postmaker">Preparar publicación para LinkedIn ↗</a> · <a href="#/library">Biblioteca académica ↗</a></p>
    </Panel>
    <Panel title="Alcance congelado">
      <p>Empresa, Laboratorio, Mundo, Economic Brain y red causal permanecen congelados. Su código y su historial se conservan.</p>
      <p>Inicio: {focus.started_on} · revisión: {focus.review_on}. No hay desbloqueo automático.</p>
      <p className="note">Quant y Fase 4 son historial heredado; no acreditan resultados del futuro monitor TES.</p>
    </Panel>
  </div>;
}
