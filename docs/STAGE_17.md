# Etapa 17 · Grafo temporal de inteligencia mundial

## Objetivo

Atlas v0.17 abre la Fase 3 con una memoria mundial local y reproducible. Modela compañías,
personas, valores, países, industrias, materias primas, organizaciones y ubicaciones; conserva
relaciones y eventos con tiempo de ocurrencia, publicación, observación y vigencia separados.

## Fuentes gratuitas

El piloto usa exclusivamente fuentes públicas sin credencial:

- World Bank Indicators para observaciones macroeconómicas;
- Wikidata Query Service para relaciones corporativas y liderazgo;
- UN Comtrade Public API para dependencias comerciales declaradas;
- GDELT Event Database para eventos codificados.

Cada respuesta original queda en caché inmutable con URI exacta, proveedor, licencia, hora de
observación y SHA-256. El modo `--offline` reconstruye el artefacto solo desde esa caché y rechaza
cualquier payload alterado.

## Semántica temporal

Una relación solo es visible cuando su publicación y observación no están en el futuro y el corte
cae dentro de su intervalo de vigencia. Los eventos conservan por separado `event_time`,
`published_at` y `observed_at`. El grafo rechaza referencias huérfanas, identidades conflictivas y
fuentes sin hash.

GDELT aporta codificación automática CAMEO, no hechos verificados por Atlas. El piloto exige dos
países actores distintos y usa etiquetas prudentes `reported_*`. Código, métricas de cobertura y
URL original permanecen visibles; cualquier interpretación requiere revisión humana.

## Evidencia real

La corrida offline `world-20260823T063250513958Z-31ef4fe2`, reconstruida desde dieciocho fuentes
previamente descargadas, contiene:

- 239 entidades de ocho tipos y 262 relaciones;
- 200 eventos transfronterizos y 231 enlaces evento-entidad;
- 171 observaciones macro y 11 flujos comerciales;
- todas las comprobaciones bloqueantes aprobadas;
- cero credenciales de broker, recomendaciones u órdenes.

## Definición de terminado

- Identidades, fuentes, relaciones y eventos tienen claves estables.
- Tiempo, procedencia, confianza y vigencia no se pierden en la normalización.
- Las cuatro fuentes obligatorias están presentes y permiten replay offline.
- Existen personas, activos, empresas, países y eventos en la corrida real.
- La auditoría rechaza datos huérfanos, futuros o sin fuente verificable.
- `investment_ready` y `live_trading` permanecen falsos.
