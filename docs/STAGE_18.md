# Etapa 18 · Propagación de exposición trazable

## Objetivo

Atlas v0.18 convierte el grafo temporal en caminos explicables de exposición. Parte de una entidad
enlazada a un evento y recorre relaciones permitidas hasta una profundidad limitada, conservando
cada entidad, relación, fuente y puntuación del camino.

## Contrato de propagación

Cada relación declara dirección y peso de propagación. La puntuación de un camino combina:

```text
severidad del evento × confianza del vínculo inicial × pesos de relaciones × decaimiento temporal
```

La búsqueda es determinista, evita ciclos, exige una puntuación mínima y limita los caminos por
entidad. Para evitar falsa precisión por rutas correlacionadas, la exposición evento-entidad usa el
mejor camino válido; no suma rutas como si fueran probabilidades independientes.

## Resumen de presión

El índice por entidad separa exposición adversa y de oportunidad. Combina 70 % de la exposición
máxima con 30 % de la media de las cinco principales del mismo signo. `net_pressure` es la
diferencia diagnóstica entre ambas; no estima pérdida, retorno ni probabilidad.

## Evidencia real

La corrida `world-20260823T063250513958Z-31ef4fe2` produjo 35.081 exposiciones y 192 resúmenes de
entidad. Cada fila conserva evento, polaridad, profundidad mínima, cantidad de caminos, fuentes y
el camino principal serializado. Compañías y valores del universo piloto tienen exposición
explicable y la auditoría completa está aprobada.

## Definición de terminado

- La misma entrada genera exactamente los mismos caminos y puntuaciones.
- Ningún camino puede viajar contra la dirección declarada ni atravesar una relación vencida.
- Los ciclos se bloquean y la profundidad y el presupuesto están acotados.
- Cada exposición vuelve a sus fuentes y relaciones exactas.
- La agregación no se presenta como probabilidad ni recomendación.
- Existen pruebas de dirección, decaimiento, ciclos, cortes temporales y replay.
