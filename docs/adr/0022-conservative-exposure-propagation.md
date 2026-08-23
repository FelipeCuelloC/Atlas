# ADR 0022 · Propagación conservadora y explicable

## Estado

Aceptado para Atlas v0.18.

## Contexto

Sumar todas las rutas entre un evento y una entidad saturó el índice porque subsidiarias, países e
industrias generan caminos correlacionados. Interpretarlos como evidencia independiente producía
falsa precisión.

## Decisión

Conservar todos los caminos válidos para auditoría, pero usar el de mayor puntuación en cada par
evento-entidad. Agregar por entidad con máximo y media acotada, separar polaridades y llamar al
resultado presión diagnóstica, nunca probabilidad o pérdida esperada.

## Consecuencias

El resultado es estable, trazable y menos sensible a duplicación estructural. Puede subestimar
riesgos verdaderamente independientes; esa calibración necesitará resultados prospectivos y no se
resolverá ajustando pesos retrospectivamente.
