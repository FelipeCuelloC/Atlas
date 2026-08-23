# Arquitectura de Atlas

## Norte

Atlas aspira a ser un sistema operativo privado de inteligencia para inversiones: unifica datos de
mercado, empresas, documentos, geopolítica e investigación; conserva memoria temporal; ejecuta
experimentos reproducibles; compara hipótesis; y ayuda a decidir dentro de límites de riesgo.

```text
Fuentes -> Ingesta -> Datos versionados -> Calidad/linaje -> Investigación
                                              |                 |
                                              v                 v
                                      Memoria temporal      Riesgo/cartera
                                              |                 |
                                              +------> Terminal <+
                                                           |
                                                  Broker simulado
```

## Capas y contratos

1. **Fuentes.** Adaptadores pequeños para mercado, SEC, macroeconomía, noticias y documentos.
2. **Ingesta.** Trabajos idempotentes que conservan fuente, hora de observación y hora de publicación.
3. **Almacén.** Parquet para archivos y DuckDB como motor local de consulta.
4. **Calidad y linaje.** Una ejecución no avanza si sus datos no superan controles explícitos.
5. **Investigación.** Features, señales, modelos y backtests sin conocimiento del futuro.
6. **Riesgo/cartera.** Restricciones y escenarios separados del modelo que propone la idea.
7. **Memoria.** Entidades y relaciones temporales con evidencia y vigencia.
8. **Terminal.** Observación, explicación y aprobación; nunca fuente oculta de lógica.
9. **Ejecución.** Adaptador aislado. Empieza en simulación y permanece desactivado por defecto.
10. **Observabilidad.** Versiones, métricas, alertas y registro de cada decisión.

## Estrategia local primero

La laptop comienza con Python, Polars, DuckDB y archivos Parquet. Todo vive dentro de una carpeta
local y portátil. Bases, informes y demás estado mutable se guardan en `.atlas-runtime`, que Git
ignora; `ATLAS_HOME` permite separarlos más adelante. Servicios permanentes, bases vectoriales,
orquestadores y motores de ejecución se incorporan únicamente cuando una necesidad medida
justifique su costo de memoria, disco y mantenimiento.

## Invariantes

- Tiempo de evento, tiempo de publicación y tiempo de ingesta son conceptos diferentes.
- La procedencia acompaña al dato hasta el informe.
- Entrenamiento, validación y prueba nunca se mezclan aleatoriamente en series temporales.
- Agentes pueden proponer; controles deterministas deciden si una acción está permitida.
- Toda dependencia externa tiene propietario, versión, licencia, plan de salida y prueba de salud.

## Contratos cuantitativos temporales

El universo no es una lista implícita: es un conjunto versionado de intervalos efectivos por
símbolo. Los snapshots actuales pueden usarse para investigación exploratoria solo si quedan
marcados como retroproyectados. La capacidad es otra capa diagnóstica separada: consume operaciones
simuladas y liquidez disponible hasta la decisión, pero nunca modifica señales ni propone capital.

La evidencia estadística tampoco consume toda la curva como si fuera validación: toma únicamente
ventanas test purgadas, conserva el fold de cada retorno y evalúa el cohorte completo con dependencia
temporal y búsqueda múltiple. Un contrato retrospectivo nunca puede elevarse silenciosamente a
registro prospectivo ni activar selección automática.

La validación hacia adelante escribe fuera de Git un ledger de observaciones con hashes enlazados.
Una corrida contemporánea puede añadir exactamente una señal por fecha; un replay histórico solo
lee y evalúa. Los resultados usan fechas posteriores a la emisión y permanecen separados tanto del
backtest como de cualquier futura capa de ejecución.

## Operación local

Research Operations coordina el núcleo sin convertirse en él. Antes de invocar Quant Lab comprueba
almacén, frescura, cobertura, disco y cadena prospectiva. Un lock evita concurrencia; una huella de
entrada evita duplicados; artefactos por corrida, heartbeat y un segundo ledger encadenado permiten
explicar qué ocurrió. El coordinador puede observar, bloquear y proponer una acción de reparación,
pero no reparar evidencia, seleccionar una estrategia ni acceder a un bróker.

## Cartera sombra

La cartera sombra consume el ledger prospectivo únicamente después de que Research Operations
supere sus barreras. Su ledger de eventos está separado del backtest: abre una cuenta nocional,
simula un fill EOD en una sesión futura y conserva valoraciones posteriores. Un replay independiente
reconstruye caja, unidades y NAV antes de aceptar cada actualización. La API solo observa artefactos;
el módulo no tiene adaptador de broker, credenciales ni capacidad de enviar órdenes.

## Decision Journal

Las tesis humanas permanecen en DuckDB como versiones temporales. El Decision Journal consulta la
última versión visible a cada corte, normaliza sus hipótesis y sella un snapshot agregado en un
tercer ledger encadenado. Probabilidad, resultado y evidencia son requisitos separados: la ausencia
de cualquiera conserva la observación, pero la excluye del score. La presentación vive en Evidence
Explorer; la lógica y las barreras permanecen en el núcleo.

## Research Work Queue

La cola v0.11 consume solo artefactos locales permitidos y visibles al corte. Normaliza cada hueco
en una propuesta con identidad estable, procedencia, prioridad y capacidad sugerida; no importa
lógica del frontend ni ejecutores de agentes. Un cuarto ledger encadenado sella cada snapshot.

`local_llm_cited_draft` expresa que una tarea podría delegarse a un modelo local dentro de un
paquete de evidencia cerrado. En v0.11 no implica que el modelo haya sido invocado; v0.12 añade un
worker separado que solo acepta esa capacidad, verifica los hashes y llama a Ollama en loopback.

El worker no importa UI ni proveedores externos. La selección, el presupuesto y la validación de
citas son deterministas; el modelo solo redacta. Un quinto ledger conserva intentos e idempotencia.
Los borradores quedan sin revisar y nunca aceptan propuestas, completan tareas, cambian código o
acceden a credenciales, broker u órdenes.

## Human Draft Review Bench

v0.13 mantiene el juicio humano en un sexto ledger separado. Antes de registrar feedback valida el
manifiesto del lote de borradores y exige confirmación explícita. El resultado mide utilidad,
controles de calidad y minutos ahorrados, pero no muta la fuente ni completa la tarea.

El frontend observa métricas y un estado vacío real mediante la API de solo lectura. La escritura
solo existe en un comando local consciente; el navegador no suplanta identidad ni permite que el
modelo se autoevalúe.

## Evidence Relevance Gate

v0.14 inserta una compuerta determinista entre la cola sellada y el worker. Tokeniza la pregunta y
los fragmentos con coincidencia exacta, calcula cobertura y score, conserva las razones del ranking
y bloquea paquetes insuficientes antes de Ollama. El fingerprint del borrador incluye la evaluación
de relevancia, de modo que cambiar política o ranking cambia la identidad del insumo.

Un preflight content-addressed ejecuta el mismo contrato sin modelo ni ledger de intentos. La API y
el frontend solo proyectan el resultado. Esta capa no interpreta semántica completa ni valida
afirmaciones: la revisión humana sigue siendo una barrera independiente.

## Evidence-Aware Batch Planner

v0.15 amplía el preflight a toda la cola elegible y separa `ready` de `planned`. Una política común
elige el lote del worker por prioridad, cobertura, score y diversidad de ticker/familia. El plan
completo entra en el fingerprint aunque solo los paquetes planificados se envíen al modelo.

Las candidatas diferidas conservan procedencia y diagnóstico, pero no se consideran rechazadas ni
completadas. El planificador tampoco puede superar el presupuesto append-only de intentos de una
cola ya utilizada.

## Ciclo de vida histórico

v0.16 separa la watchlist operativa de una cohorte histórica reproducible. El directorio oficial se
archiva por hash; la formación excluye identidades ambiguas y todo ticker reciclado. El endpoint
exacto de metadatos verifica nombre, bolsa y cobertura de cada ciclo. Un intervalo cerrado solo
puede declarar control de supervivencia cuando dos precios terminales, sus hashes y su fecha de
salida superan la auditoría.

El backtest aplica primero el retorno del último cierre y después mueve la posición a efectivo con
el mismo contrato de costos. Torneo, robustez, estrés y optimización reciben la misma tabla de
salidas. La evidencia describe una cohorte de cobertura del proveedor, no membresía de índice ni
un censo del mercado.

## Optimización e impacto

El optimizador estima parámetros únicamente con retornos anteriores a cada decisión y proyecta los
pesos sobre límites de activo, sector, liquidez y volatilidad. La capa de impacto consume las
operaciones simuladas y estado causal del mercado para producir spread, raíz cuadrada, riesgo
temporal y buckets intradía declarados.

Ambos módulos son diagnósticos: no cambian el torneo, no promueven parámetros, no eligen capital y
no importan ningún adaptador de broker. La interfaz solo lee sus artefactos mediante la API local.

## Grafo temporal mundial

v0.17 incorpora un grafo local con cinco registros inmutables: fuentes, entidades, relaciones,
eventos y enlaces evento-entidad. World Bank, Wikidata, UN Comtrade y GDELT llegan mediante
adaptadores separados que conservan payload crudo, URI, licencia, hora y SHA-256. Una consulta
point-in-time solo ve conocimiento publicado, observado y vigente al corte.

La taxonomía automática CAMEO de GDELT permanece identificada como reporte. El piloto requiere dos
países actores distintos y conserva código, cobertura y URL; no eleva la clasificación a un hecho
verificado ni a una señal financiera.

## Propagación de exposición

v0.18 recorre únicamente relaciones vigentes y en la dirección declarada. Cada camino retiene
entidades, relaciones, fuentes, profundidad y puntuación. Los ciclos y rutas débiles se bloquean y
el decaimiento temporal es explícito.

Los caminos correlacionados no se suman como probabilidades independientes. El mejor camino por
evento-entidad controla la exposición y el resumen combina máximo y media acotada por polaridad.
`net_pressure` es un índice diagnóstico, no una probabilidad, pérdida esperada ni predicción.

## Célula de agentes mundiales

v0.19 selecciona paquetes sellados para cuatro roles especializados. La capa determinista crea
siempre una propuesta; Ollama en loopback puede añadir un borrador estructurado cuyas citas se
validan contra el paquete. Un ledger encadenado conserva identidad e idempotencia.

Los agentes no importan conectores externos, código de ejecución ni broker. Todas las propuestas
requieren revisión humana y permanecen sin aceptar ni completar. La API y World Intelligence son
proyecciones de solo lectura de esos artefactos.

## Operación paper controlada

v0.20 añade una cadena separada para Fase 4: cartera sombra, sesión prospectiva, reconciliación
independiente, control operativo y compuerta de promoción. Cada capa consume artefactos sellados de
la anterior y conserva su propio manifiesto. El reconciliador no llama al replay contable del
productor, por lo que una misma implementación no actúa como juez de sí misma.

Los límites y el kill switch pueden detener la operación paper. La compuerta exige madurez y dos
roles humanos distintos ligados al fingerprint exacto de evidencia, pero aun entonces solo declara
`review_ready_execution_disabled`. No existe dependencia, interfaz ni configuración capaz de
conectar un bróker o enviar una orden en esta versión.

v0.21 liga `owner` y `risk_officer` a subjects distintos entregados por el sistema operativo. Atlas
almacena únicamente un SHA-256 derivado del SID de Windows o UID POSIX; la inscripción y el
patrocinio quedan en un ledger encadenado. Activar el kill switch sigue siendo una acción de
emergencia abierta, pero liberarlo y aprobar evidencia exige la identidad inscrita.

La continuidad de sesiones reconstruye las fechas comunes de mercado posteriores a la entrada
simulada y las compara con el ledger paper. Una valuación ausente, capturada tarde o con cobertura
parcial crea una barrera en controles y promoción. El backfill puede documentar el hueco, pero no
convertirlo en madurez prospectiva.
