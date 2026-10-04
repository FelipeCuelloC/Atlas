import { Panel } from "../ui";

export function PostmakerScreen() {
  return <div className="stack">
    <Panel title="LinkedIn · imagen del monitor semanal" aside={<span>Preparado · pendiente del Hito 2</span>}>
      <p>Este espacio generará una imagen PNG a partir del mismo análisis y corte de datos del monitor.</p>
      <p>La imagen incluirá fecha, síntesis de la curva TES, pronósticos y resultados, fuentes y el aviso educativo. LinkedIn será la vitrina; el archivo público conservará el registro verificable.</p>
      <p className="warn">No hay un monitor TES verificado para convertir en imagen. La exportación se habilitará al cerrar el Hito 2; no se generan cifras ni pronósticos de muestra para publicar.</p>
      <button disabled>Generar imagen PNG · requiere monitor verificado</button>
    </Panel>
    <Panel title="Condiciones de publicación">
      <ul><li>La imagen se deriva del monitor; no introduce un análisis paralelo.</li><li>Los pronósticos se registran antes de producir la pieza.</li><li>La publicación en LinkedIn la realiza el usuario.</li><li>Análisis educativo, no asesoría de inversión.</li></ul>
    </Panel>
  </div>;
}
