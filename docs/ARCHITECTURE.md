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
paquete de evidencia cerrado. No implica que el modelo haya sido invocado. La futura ejecución será
otro componente con permisos, sandbox, presupuesto y auditoría propios; la cola actual conserva
red, código, credenciales, broker y órdenes desactivados.
