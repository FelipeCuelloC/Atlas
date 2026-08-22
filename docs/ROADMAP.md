# Hoja de ruta

## Fase 0 · Cimientos confiables

- [x] Almacén local, contratos de datos, control temporal, simulador mínimo y manifiestos.
- [x] Primera fuente real en modo lectura: SEC/EDGAR con caché, hashes y expediente HTML.
- [x] Fuentes reales de precios desacopladas; Tiingo EOD gratuito es el proveedor predeterminado.
- [x] CI en Windows y vigilancia automática de dependencias.
- [x] Escaneo de vulnerabilidades y secretos en CI.
- [x] Normalizador SEC inicial con corte temporal, cinco años, ocho trimestres y auditoría.

## Fase 1 · Analista aumentado

- Perfil temporal por empresa: estados financieros, eventos, tesis, riesgos y evidencia.
- Terminal local con búsqueda, comparaciones, alertas y explicación de cada cifra.
- Registro de hipótesis y resultado posterior para medir la calidad de nuestras decisiones.

La especificación ejecutable de esta fase vive en `docs/STAGE_2.md` bajo el nombre de producto
"Atlas Analyst Workbench".

## Fase 2 · Laboratorio cuantitativo

- Validación walk-forward/purgada, costos realistas y sesgos documentados.
- Torneo de estrategias con MLflow, DVC y monitoreo de degradación.
- Construcción de cartera con restricciones y pruebas de estrés.

## Fase 3 · Inteligencia mundial

- Grafo temporal de compañías, personas, activos, cadenas de suministro y eventos geopolíticos.
- Propagación de exposición con fuente, confianza y vigencia.
- Agentes especializados que generan investigaciones y propuestas revisables.

## Fase 4 · Operación controlada

- Paper trading continuo y reconciliación independiente.
- Interruptor de emergencia, límites duros y separación de permisos.
- Solo tras evidencia sostenida: piloto real de tamaño mínimo con aprobación humana.

