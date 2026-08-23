# ADR 0020 · Optimización robusta e impacto antes de un motor externo

## Estado

Aceptado para Atlas v0.16.

## Contexto

El torneo comparaba señales bajo costos lineales y ADV causal, pero no probaba una cartera
optimizada con restricciones conjuntas ni un costo no lineal por participación. Adoptar de inmediato
Qlib, vectorbt, skfolio, LEAN o NautilusTrader habría añadido superficie operativa antes de fijar
las semánticas que Atlas necesita auditar.

## Decisión

Mantener dos módulos Polars/Python pequeños: un optimizador walk-forward con shrinkage y límites de
activo, sector, liquidez y volatilidad; y un laboratorio de ejecución con spread, impacto de raíz
cuadrada, riesgo temporal y curva intradía declarada. Ambos consumen solamente estado disponible al
corte, generan diagnósticos reproducibles y carecen de adaptador de órdenes.

## Consecuencias

Atlas obtiene una referencia medible de factibilidad, turnover y sensibilidad sin servicio ni
dependencia nueva. La curva intradía no es microestructura observada y el optimizador retrospectivo
no prueba desempeño futuro. Ninguno puede elegir estrategia, AUM o ejecución.

## Criterio para ampliar

Un motor especializado entra solo si supera esta referencia en exactitud, velocidad o cobertura,
mantiene el contrato temporal y de salidas forzadas, conserva hashes portátiles y puede funcionar
sin broker ni credenciales de ejecución.
