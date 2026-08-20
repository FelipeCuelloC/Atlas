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
