# Contrato de datos SEC/EDGAR

## Fuentes oficiales

Cada expediente fresco usa como máximo tres recursos públicos:

1. `company_tickers_exchange.json` para resolver ticker, CIK y bolsa.
2. `data.sec.gov/submissions/CIK##########.json` para perfil e historial reciente.
3. `data.sec.gov/api/xbrl/companyfacts/CIK##########.json` para hechos XBRL.

No requieren API key. El acceso automatizado sí requiere un `User-Agent` declarado y debe respetar
el límite publicado de diez solicitudes por segundo. Atlas espera 150 ms entre solicitudes, usa
caché de seis horas para empresas y de siete días para el índice, y nunca rastrea páginas.

## Tiempos que Atlas conserva

- `end_date`: final del periodo económico al que pertenece el hecho.
- `filed_date`: fecha oficial en que SEC recibió el formulario.
- `observed_at`: momento en que Atlas vio la respuesta.
- `acceptance_datetime`: sello de aceptación cuando SEC lo publica.

Un dato solo puede estar disponible para investigación a partir de `filed_date`/`observed_at`, nunca
desde `end_date`. Conservar estas fechas es obligatorio para futuros backtests sin fuga temporal.

## Procedencia

Las respuestas completas se guardan en `.atlas-runtime/raw/sec`. Cada instantánea tiene SHA-256,
URL y hora de observación. Los hechos normalizados heredan esos campos. El expediente incluye un
manifiesto que permite regresar desde una cifra hasta la respuesta fuente.

## Métricas normalizadas inicialmente

- Ingresos, utilidad operativa y utilidad neta.
- Activos, pasivos, patrimonio y efectivo.
- Flujo de caja operativo y gasto de capital.
- EPS diluido y acciones en circulación.

Atlas escoge una etiqueta US-GAAP prioritaria por métrica para no mezclar conceptos incompatibles.
Solo admite hechos provenientes de 10-K, 10-Q, 20-F y 6-K, incluyendo enmiendas. Cada hecho tiene un
identificador determinista basado en CIK, concepto, unidad, periodo, fecha de presentación y acceso.

## Límites de interpretación

- XBRL puede contener extensiones, unidades o periodos distintos entre emisores.
- Una enmienda o reexpresión puede modificar valores históricos.
- El último hecho disponible no equivale a doce meses móviles ni a consenso.
- El archivo ticker/CIK de SEC no garantiza exactitud o cobertura completa.
- Las cifras se muestran como fueron presentadas; todavía no se ajustan partidas extraordinarias.
- Este contrato no calcula valoración ni recomienda comprar o vender.
