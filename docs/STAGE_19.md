# Etapa 19 · Cierre de Inteligencia Mundial

## Objetivo

Atlas v0.19 cierra la Fase 3 con una célula de cuatro agentes especializados y una pantalla
World Intelligence conectada a la API local. El sistema organiza investigación revisable sobre el
grafo sellado; no decide una inversión ni ejecuta trabajo de forma autónoma.

## Agentes especializados

- Geopolitical Risk Analyst: eventos, países y exposición transfronteriza.
- Supply Chain Analyst: comercio, materias primas y concentración de dependencias.
- Corporate Network Analyst: compañías, valores, liderazgo, industrias y subsidiarias.
- Macro Regime Analyst: observaciones macro y exposición país.

Cada agente recibe como máximo ocho evidencias selladas. La propuesta determinista siempre existe;
Ollama puede añadir un borrador JSON desde loopback. Atlas valida el esquema y cada cita y mapea
índices suministrados a identificadores completos. Una salida inválida queda registrada como fallo,
sin sustituir la propuesta base.

Todas las propuestas nacen `proposed_for_review`: una persona debe verificarlas. Ninguna se acepta,
completa tareas, modifica tesis, crea recomendaciones o llama a un broker.

## API y terminal

La API de solo lectura incorpora registro, última corrida y tablas paginadas de World Intelligence,
además de corridas y propuestas de agentes. La pantalla muestra:

- integridad, frescura, fuentes y volumen del grafo;
- presión diagnóstica con advertencia de que no es una probabilidad;
- eventos codificados y enlace a la fuente;
- dependencias comerciales observadas;
- propuestas, evidencias y estado de revisión humana;
- recomendación nula, trading apagado y órdenes en cero.

Los previews están acotados; `exposures.csv` y `exposure_paths.csv` permanecen paginados para no
transportar decenas de megabytes al navegador.

## Evidencia real de cierre

Agentes `world-agents-20260823T063303962343Z-0c25fbf3`:

- cuatro agentes, cuatro propuestas y 32 evidencias selladas;
- cuatro solicitudes loopback y cuatro borradores validados;
- cero red externa, propuestas aceptadas, trabajo completado, broker u órdenes;
- todas las comprobaciones bloqueantes aprobadas.

La pantalla fue verificada contra la corrida real: API conectada, navegación funcional, sin overlay
ni errores de consola y con la frontera research-only visible.

## Definición de terminado

- Grafo, exposición y cuatro agentes funcionan sobre una corrida real sellada.
- Citas, hashes, manifiestos y ledger de agentes son verificables e idempotentes.
- API y frontend muestran datos reales sin leer rutas arbitrarias.
- Los listados grandes están paginados y las fuentes pueden inspeccionarse.
- Pruebas, Ruff, TypeScript, build y recorrido visual están aprobados.
- Recomendación, aceptación automática, trabajo completado, broker, órdenes y trading real siguen
  deshabilitados.
