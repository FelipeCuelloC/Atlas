# ADR 0021 · Grafo temporal propio antes de una base especializada

## Estado

Aceptado para Atlas v0.17.

## Contexto

La Fase 3 necesita entidades, relaciones, eventos, procedencia y consultas point-in-time. Adoptar
Graphiti, Qdrant o pgvector antes de fijar esas semánticas introduciría servicios y migraciones sin
garantizar tiempo bitemporal ni portabilidad local.

## Decisión

Implementar primero registros inmutables pequeños y un grafo temporal en Python. Cada elemento
conserva fuente, publicación, observación y vigencia; los artefactos se exportan a JSON/CSV con
hashes. La interfaz depende del contrato, no del motor interno.

## Consecuencias

Atlas obtiene una referencia auditable, offline y sin servicio permanente. No ofrece todavía
consultas distribuidas, embeddings ni escalado a millones de nodos.

## Criterio para ampliar

Un motor externo entra cuando una medición real pruebe que memoria, latencia o búsqueda semántica
superan esta base y el candidato preserve replay, corte temporal, hashes y exportación completa.
