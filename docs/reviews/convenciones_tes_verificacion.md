# Verificación de convenciones TES contra fuentes oficiales

Fecha de consulta: 2026-10-12. Análisis educativo, no asesoría de inversión. Alcance: los supuestos de
`config/tes_conventions.json` (`verified: false`). Solo fuentes oficiales o primarias; las páginas que
bloquearon el acceso quedan como "no verificado por bloqueo". Los resultados de buscador no se
tratan como lectura directa salvo cuando se indica "leída".

## Tabla

| Supuesto | Valor en el repo | Veredicto | Fuente (título + URL) | Cita corta | Qué cambiaría en el repo si está mal |
|---|---|---|---|---|---|
| Capitalización de la curva cero (`zero_compounding`) | `effective_annual` | **Sin fuente** | Banco de la República, glosario "Títulos de tesorería (TES)" (leída): https://www.banrep.gov.co/es/glosario/tes ; Banrep, Boletín de indicadores económicos `bie.pdf` (leído, nota de pie): https://www.banrep.gov.co/sites/default/files/paginas/bie.pdf | "estiman utilizando la metodología de Nelson y Siegel" (bie.pdf, nota de pie de las tasas spot) | Ninguna fuente leída declara EA ni continua. Si fuera continua: cambiar `zero_compounding` y reescribir forwards, tasa par e inflación implícita (13,06 % continua = 13,95 % EA, unos 89 pb). |
| Tasa de política (`policy_rate_convention`) | `effective_annual` | **No verificado por bloqueo** | Banrep, glosario "Tasa de interés de intervención o de política monetaria": https://www.banrep.gov.co/es/glosario/tasa-interes-politica-monetaria (el sitio redirigió a una verificación anti-bot de terceros; no se evadió) | Sin cita (no se pudo leer). Un resumen de buscador la presenta como "12,25%" sin decir EA; no cuenta como fuente. | Si no fuera EA: cambiar `policy_rate_convention` y el spread cero 1a − política y la tasa real. Abrir a mano también el comunicado de la Junta (https://www.banrep.gov.co/es/comunicados-junta). |
| Frecuencia de cupón (`coupon_frequency`) | `1` | **Confirmado** | Banrep, glosario TES (leída): https://www.banrep.gov.co/es/glosario/tes ; Min. Hacienda, Resolución 20 de 2007, art. 2 num. 3 (leída; derogada): https://www.cancilleria.gov.co/sites/default/files/Normograma/docs/pdf/resolucion_minhacienda_0020_2007.pdf | "Usualmente los TES pagan un cupón anual fijo" (Banrep) | Nada. Es práctica general; un TES individual puede diferir (cada emisión fija sus condiciones), pero el catálogo de instrumentos está vacío. |
| Base de conteo (`day_count`) | `365_no_leap` | **Confirmado solo en normas derogadas; la norma vigente no se leyó** | Min. Hacienda, Resolución 20 de 2007 num. 10 (leída; derogada por art. 7 de la Res. 1212 de 2008): https://www.cancilleria.gov.co/sites/default/files/Normograma/docs/pdf/resolucion_minhacienda_0020_2007.pdf ; Resolución 6206 de 2006 (leída; derogada por la Res. 20/2007): https://www.cancilleria.gov.co/sites/default/files/Normograma/docs/pdf/resolucion_minhacienda_6206_2006.pdf | "base de conteo 365/365" (Res. 20/2007); las dos resoluciones cuentan febrero como 28 días también en bisiestos, lo que coincide con `365_no_leap`. | Hay que leer la Res. 1212 de 2008 (Diario Oficial 46.977, 2 mayo 2008) y la norma o decreto de emisión vigente. Si la regla cambió: modificar `day_count` y el devengo de carry. Además, esta base es la del cupón en emisión; el cálculo en mercado secundario no se acredita aquí. |
| Convención del rendimiento (`yield_convention`) | `effective_annual` | **Sin fuente** | Ninguna fuente primaria leída define la convención de rendimiento secundario. Pendiente: documento técnico "Método de Estimación de la Curva Cero Cupón para Títulos TES tasa fija en pesos", Superfinanciera/BVC (mencionado por buscador; no leído; ubicar desde https://www.superfinanciera.gov.co/) | Sin cita. | Si fuera otra (p. ej. nominal con periodicidad anual): cambiar `yield_convention` y la duración, convexidad y precio del bono par. |
| Parámetro τ de Nelson-Siegel (`ns_tau_years`) | `2.0` | **Sin fuente** (Nelson-Siegel sí está confirmado, τ no) | Banrep, glosario TES (leída): https://www.banrep.gov.co/es/glosario/tes ; Banrep, `bie.pdf` (leído): https://www.banrep.gov.co/sites/default/files/paginas/bie.pdf ; Banrep, Borrador de Economía 854 (leído por extracción de texto): https://www.banrep.gov.co/sites/default/files/publicaciones/archivos/be_854.pdf | "El Banco calcula esa curva «mediante la metodología de Nelson y Siegel (1987)»" (glosario; cita literal parcial) | Nelson-Siegel con optimización contra precios de mercado de TES en pesos: confirmado. Los betas se publican como serie aparte, pero no se halló τ ni la forma funcional exacta. τ=2 sigue siendo una elección de Atlas (por eso se publica la sensibilidad a 1, 2 y 3). Si el valor oficial difiere: cambiar `ns_tau_years` y la rejilla. |

## Observaciones adicionales

- La página "La curva Spot (Cero Cupón)" de Banrep (https://banrep.gov.co/es/curva-spot-cero-cupon) describe una
  estimación con splines cúbicos suavizados (Borrador de Economía 213, 2002). No contradice la serie
  actual, que Banrep describe con Nelson-Siegel, pero conviene no citarla como metodología de la serie
  de Suameca.
- Banrep indica que la serie histórica de tasas cero cupón de TES en pesos se actualizó el 4 de marzo de 2019
  tras un ajuste metodológico (`bie.pdf`). Para una serie desde 2003 conviene saber qué cambió; no se halló el detalle.
- Los nodos 1, 5 y 10 años (glosario de Banrep) están respaldados; la lista completa de nodos de la serie no se verificó.
- Las resoluciones citadas están derogadas; sirven como evidencia histórica de la convención, no como norma vigente.

## Lo que el dueño debe abrir y confirmar a mano

1. Ficha de la serie en Suameca (notas de la serie "Tasas cero cupón TES", incluida la de Betas TES), buscando
   "efectiva anual", la fórmula Nelson-Siegel y el valor o estimación de τ:
   https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/640001/deuda_publica_tasas_cero_cupon_tes/
2. Glosario de la tasa de política (bloqueado por anti-bot) y el último comunicado de la Junta, para ver si dicen "efectiva anual":
   https://www.banrep.gov.co/es/glosario/tasa-interes-politica-monetaria
3. Texto de la Resolución 1212 de 2008 del Ministerio de Hacienda (Diario Oficial 46.977) y la resolución o decreto de emisión
   vigente de los TES clase B: sección de cálculo de intereses y base de conteo.
4. Documento técnico "Método de Estimación de la Curva Cero Cupón para Títulos TES tasa fija en pesos" del proveedor de precios
   (sistema de valoración de la Superfinanciera / BVC / Precia): fórmula, capitalización y τ.
5. Para el rendimiento secundario: reglamento del MEC/SEN o manual de convenciones del proveedor de precios.

## Recomendación

No poner `"verified": true` todavía: solo el cupón anual está confirmado, la base 365 está respaldada solo por normas derogadas, y capitalización, tasa de política, rendimiento y τ siguen sin fuente.
