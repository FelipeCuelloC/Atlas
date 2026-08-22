# Contrato de analítica y monitoreo · Etapa 2

## Valoración por escenarios

Atlas ejecuta una sensibilidad determinista de EPS y múltiplo de salida. No es un DCF, un precio
objetivo ni una recomendación. Cada fila conserva:

- EPS diluido anual de entrada, periodo, `row_id` y `source_id` SEC;
- crecimiento, múltiplo, descuento y horizonte explícitos del escenario;
- fórmula y versión del modelo;
- valor futuro y valor presente por acción calculados;
- etiqueta `derived_scenario` y confianza `exploratory_not_target_price`.

La fórmula es:

```text
EPS futuro = EPS reportado × (1 + crecimiento)^años
valor presente por acción = EPS futuro × P/E de salida ÷ (1 + descuento)^años
```

Los supuestos viven en `config/valuation_scenarios.json`. Si el EPS anual no existe o no es positivo,
el modelo declara `unavailable`; no sustituye datos, no fuerza un resultado y no calcula potencial
contra el precio de mercado.

## Alertas explicables

Cada investigación guarda un snapshot compacto de formularios y métricas. La siguiente corrida
compara únicamente contra un snapshot anterior cuyo `as_of` no sea posterior al corte actual.

Atlas alerta por:

- un 10-K, 10-Q u 8-K que no estaba en el snapshot previo;
- cambios de margen de al menos 2 puntos porcentuales;
- cambios de otras métricas porcentuales de al menos 5 puntos;
- cambios de FCF de al menos 20 %;
- cambios de otras métricas no porcentuales de al menos 15 %.

Cada alerta contiene valores, periodos, umbral, explicación, fuentes y estado
`open_needs_human_review`. Una alerta no cambia por sí sola la tesis y nunca dispara una operación.
La primera corrida establece la línea base sin producir falsos avisos.

## Hipótesis medibles

Una hipótesis humana tiene texto, métrica, operador, umbral y fecha límite. El comando
`atlas thesis-add` crea una nueva versión de tesis y la próxima investigación la evalúa con ratios
trazables. Los estados posibles son `open`, `met`, `not_met` y `needs_definition`.

Una condición satisfecha puede pasar a `met` antes de su fecha límite. Una condición no satisfecha
solo pasa a `not_met` una vez vencido el plazo. Los estados terminales y sus evidencias se conservan
en versiones posteriores.

## Límites

- Los supuestos no son hechos observados y se muestran como tales.
- No existe consenso, recomendación, tamaño de posición ni ejecución de órdenes.
- Los umbrales detectan cambios; no determinan materialidad legal ni económica por sí solos.
- Toda alerta, escenario e hipótesis requiere revisión humana antes de una decisión.
