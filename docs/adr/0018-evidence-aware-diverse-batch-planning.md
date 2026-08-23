# ADR 0018 · Planificación diversa del lote local

## Estado

Aceptado para Atlas v0.15.

## Contexto

La cola real contenía 49 candidatas de prioridad media. Las primeras siete pertenecían a AAPL, por
lo que el límite de tres tareas seleccionaba una sola empresa. Ordenar solo por score después
concentraba el lote en la misma familia `operating_cash_flow` para tres emisores. Ambos resultados
desperdician revisión humana y reducen aprendizaje operativo.

## Decisión

Evaluar toda candidata con Evidence Gate y aplicar un plan estable por prioridad, cobertura y score.
Antes de rellenar el lote, exigir diversidad conjunta de ticker y familia de pregunta; después,
diversidad de ticker. Conservar ranking, estado y posición en cada paquete. El worker y el preflight
deben usar la misma función, y el fingerprint del worker debe incluir el plan completo.

## Consecuencias

Un lote pequeño cubre más empresas y tipos de investigación sin aumentar solicitudes al modelo.
La heurística sigue siendo operativa: no aprende de retornos, no recomienda activos y no afirma que
una tarea diversa sea más valiosa. La prioridad humana explícita siempre domina score y diversidad.

## Criterio para ampliar

Cambiar pesos o introducir aprendizaje requerirá feedback humano suficiente, evaluación
prospectiva contra una política base y métricas de utilidad por familia y dificultad. Hasta
entonces, el plan permanece simple, explicable y versionado.

