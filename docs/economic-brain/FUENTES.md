# Fuentes, investigación y permisos

Consultadas el 3 de octubre de 2026. Son referencias para el diseño y adaptadores candidatos;
no se instaló una dependencia, descargó un dataset completo ni se configuró una credencial.
Acceso público no garantiza derecho a redistribuir datos de terceros. La futura adopción exige
verificar términos por serie, autenticación, límites, seguridad y almacenamiento permitido.

| Fuente | Papel | Precaución de diseño |
|---|---|---|
| [FRED/ALFRED: periodos reales](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html) | Información conocida a una fecha y revisiones | Mantener vintages y fecha de publicación; permisos por serie y clave fuera de Git |
| [FRED: USREC](https://fred.stlouisfed.org/series/USREC) | Etiqueta mensual basada en cronología NBER | Excluye mes del pico; no es un nowcast sin retraso |
| [NBER: procedimiento de fechado](https://www.nber.org/research/business-cycle-dating/business-cycle-dating-procedure-frequently-asked-questions) | Definición y resolución de recesión | Fechado retrospectivo; resultados aún no anunciados permanecen pendientes |
| [NY Fed: curva de tipos](https://www.newyorkfed.org/research/capital_markets/ycfaq) | Baseline externo y metodología de recesión a doce meses | No confundir ocupación a horizonte con inicio dentro de ventana |
| [Federal Reserve: probabilidades de recesión](https://www.federalreserve.gov/econres/notes/feds-notes/predicting-recession-probabilities-using-the-slope-of-the-yield-curve-20180301.html) | Comparación de preguntas y limitaciones de curva de tipos | Un indicador no es garantía; revisar target antes de comparar |
| [IMF WEO: agregados](https://www.imf.org/en/publications/weo/weo-database/2024/april/groups-and-aggregates) | Fundamento de pesos PPP y de agregados | Esta edición describe metodología, no fija pesos actuales para una corrida |
| [IMF WEO: FAQ](https://data.imf.org/Datasets/WEO/Frequently-Asked-Questions) | Definiciones, proyecciones y revisiones | Distinguir dato observado de proyección y congelar edición |
| [OECD: tablas ICIO](https://www.oecd.org/en/data/datasets/inter-country-input-output-tables.html) | Canales de insumo-producto transfronterizos | Frecuencia anual y cobertura; revisión de licencia antes de ingesta |
| [BIS: estadísticas consolidadas](https://data.bis.org/topics/CBS) | Exposición bancaria por país y base de riesgo | No mezclar localización con consolidación; condiciones de uso propias |
| [BIS: alertas de crisis](https://www.bis.org/publications/qr-201803/early-warning-indicators-banking-crises-expanding-family) | Rareza, estabilidad y evaluación de alertas | Sensibilidad a episodios comunes y muestra pequeña |
| [NY Fed: GSCPI](https://www.newyorkfed.org/research/policy/gscpi) | Diagnóstico de presiones de suministro | Un índice de presión no es probabilidad de guerra o interrupción |
| [EIA: STEO](https://www.eia.gov/outlooks/steo/report/) | Energía, oferta y supuestos prospectivos | Pronósticos de EIA son insumos fechados; no son resultados ya ocurridos |
| [EIA: incertidumbre de precios](https://www.eia.gov/outlooks/steo/special/pdf/2009_sp_05.pdf) | Contexto de incertidumbre e información de mercado | Probabilidades implícitas de mercado no equivalen a probabilidades físicas |
| [Gneiting y Raftery: scoring probabilístico](https://sites.stat.washington.edu/people/raftery/Research/PDF/Gneiting2007jasa.pdf) | Scoring propio, distribuciones y evaluación | Calidad de un score no sustituye validación temporal y muestra suficiente |

Fuentes adicionales por contratar: BLS/BEA para primeras publicaciones, datos de tipos y crédito,
World Bank para estructura macro, UN Comtrade para productos, precios/dividendos de índices o ETF
y exposición geográfica/sectorial de empresas. Atlas ya tiene algunos adaptadores, pero su licencia,
cobertura y disponibilidad temporal deben revalidarse para esta finalidad.

Noticias y GDELT generan candidatos de investigación, no certezas ni probabilidades por conteo.
Un futuro feed de mercados predictivos, si se desea, conserva su pregunta, precio, volumen,
reglas y fricción como señal externa; no se instala bróker ni se equipara precio con verdad.

No se adoptan librerías de redes neuronales en esta propuesta. Primero aprovechar numpy/scipy
si el laboratorio final de Claude las mantiene y supera sus controles. Cualquier framework nuevo
se evalúa por licencia, mantenimiento, dependencias, vulnerabilidades y compatibilidad Windows.

La página FAQ de NBER apareció en la búsqueda oficial, pero no pudo abrirse con el lector web
de esta sesión. La convención mensual se contrastó en la página de USREC de FRED. Antes de
activar el evento se debe archivar su contrato de resolución y verificar ambas fuentes.
