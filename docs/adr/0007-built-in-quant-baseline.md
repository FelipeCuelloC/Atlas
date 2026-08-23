# ADR 0007 · Línea base cuantitativa propia antes de adoptar plataformas pesadas

## Estado

Aceptado.

## Decisión

Atlas implementa primero un motor determinista pequeño sobre Polars y DuckDB. El motor declara
features, desfase de ejecución, costos, restricciones, folds, referencias y hashes en artefactos
portátiles. MLflow, DVC, Qlib, vectorbt, skfolio y otros candidatos permanecen como integraciones
evaluables, no como código copiado ni dependencias obligatorias.

## Razón

Una laptop puede auditar esta línea base sin servicios persistentes y sin ocultar supuestos detrás
de un framework. También crea un resultado de referencia contra el cual medir si una dependencia
nueva aporta velocidad, rigor o capacidad suficiente para compensar su costo operativo.

## Consecuencias

- El primer torneo usa configuraciones y manifiestos locales, no un servidor de tracking.
- La interfaz consume JSON/CSV y no contiene lógica de inversión.
- La línea base es extensible, pero no intenta reemplazar motores especializados a escala.
- Una adopción futura requiere licencia, seguridad, benchmark, plan de salida y ADR propios.
