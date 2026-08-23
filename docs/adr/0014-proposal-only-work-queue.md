# ADR 0014 · Cola de trabajo solo propositiva

## Estado

Aceptado para Atlas v0.11.

## Contexto

Atlas ya produce alertas, preguntas abiertas, esperas temporales y huecos de decisión. Dejarlos
dispersos obliga a reconstruir prioridades a mano; ejecutarlos autónomamente mezclaría observación,
juicio y acción antes de tener permisos, evaluación o aislamiento suficientes. La posibilidad de
usar Ollama como ayudante local hace especialmente importante distinguir delegación candidata de
ejecución real.

## Decisión

Crear un snapshot determinista a partir de una lista cerrada de artefactos locales. Cada propuesta
conserva origen, hash, prioridad, capacidad sugerida y revisión humana obligatoria. Una huella de
fuentes y tareas sella un único resultado por fecha en un ledger encadenado.

v0.11 no incorpora un worker. `local_llm_cited_draft` es una etiqueta de elegibilidad, no una
invocación a Ollama. La API continúa siendo de solo lectura y la pantalla no incluye botones para
ejecutar, aprobar o modificar una tarea.

## Consecuencias

Atlas puede explicar qué conviene investigar después y preparar una futura capa de delegación sin
ganar capacidades mutables accidentalmente. Algunas tareas quedarán pendientes aunque sean
automatizables; ese costo es intencional hasta medir calidad, presupuesto y aislamiento.

## Criterio para ampliar

Un worker local requerirá otro ADR, un sandbox sin red por defecto, paquetes de evidencia cerrados,
presupuesto y timeout, salida estructurada, revisión humana, ledger de intentos y pruebas contra
prompt injection. Seguirá sin tener acceso a broker, credenciales, recomendaciones ni órdenes.
