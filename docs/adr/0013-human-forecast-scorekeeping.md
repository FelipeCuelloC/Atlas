# ADR 0013 · Scorekeeping de pronósticos humanos

## Estado

Aceptado para Atlas v0.10.

## Contexto

Atlas ya conserva hipótesis medibles dentro de tesis versionadas, pero contar `met` y `not_met` no
distingue una predicción obvia de una predicción incierta ni permite detectar sobreconfianza. Un
modelo de lenguaje tampoco debe inventar retrospectivamente la probabilidad que una persona habría
asignado antes de conocer el resultado.

## Decisión

Añadir una probabilidad humana opcional al crear la hipótesis y construir un journal agregado,
separado de la tesis mutable. Solo las resoluciones binarias que conservan probabilidad previa y
evidencia identificada reciben Brier y log-loss. Las observaciones no calificables siguen en el
registro y explican por qué no se puntuaron.

El journal sella un snapshot por fecha mediante una huella de las tesis visibles y un ledger
encadenado. Una fuente revisada no puede reemplazar silenciosamente el mismo corte. La API es de
solo lectura y el frontend no permite editar probabilidades ni resolver hipótesis.

## Consecuencias

Atlas puede aprender sobre nuestra calibración sin convertir resultados escasos en una afirmación
de habilidad. Las hipótesis existentes sin probabilidad no se descartan, pero tampoco se imputan.
El primer journal real puede estar vacío y seguirá siendo un resultado correcto.

## Criterio para ampliar

Añadir intervalos de incertidumbre, calibración por dominio o modelos jerárquicos solo después de
acumular al menos 30 resoluciones calificables y revisar manualmente la semántica de las métricas.
Cualquier ampliación debe mantener probabilidades previas inmutables, evidencia de resolución y
separación completa de recomendaciones y ejecución.
