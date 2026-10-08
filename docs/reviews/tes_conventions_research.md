# Verificacion de convenciones TES (Atlas) - investigacion web

Fecha de consulta: 2026-10-07.

**Limitacion metodologica importante.** Las paginas de banrep.gov.co (www y sin www) respondieron a las
lecturas directas con una redireccion a un servicio anti-bot (perfdrive/ShieldSquare); no se intento
eludirla. Los hosts suameca.banrep.gov.co dieron error de certificado ("unable to verify the first
certificate"). Por tanto, las citas de fuentes Banrep marcadas **[extracto de buscador]** provienen del
texto devuelto por el motor de busqueda para esa URL, NO de una lectura directa de la pagina. Las marcadas
**[leido directo]** si se leyeron directamente. Antes de usarlas en un documento de cumplimiento, el
propietario debe abrir cada URL en un navegador y confirmar la frase. No es asesoria legal.

---

## A1. Curva cero cupon TES de Banrep (pesos y UVR)

**Parcial:** metodologia Nelson-Siegel confirmada; las betas (parametros) se publican como series; convencion
de capitalizacion de las tasas cero NO verificada; lista completa de nodos NO verificada; ids de dataflow
SDMX NO verificados.

Evidencia:
- Metodologia. https://www.banrep.gov.co/es/glosario/tes [leido directo via WebFetch, 2026-10-07]: "mediante la metodologia de Nelson y Siegel (1987)"; tambien "tecnicas de bootstraping" y "Usualmente los TES pagan un cupon anual fijo". Esa pagina enlaza a la serie: https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/640001/deuda_publica_tasas_cero_cupon_tes (id de serie/tema 640001, no se pudo abrir por certificado).
- Insumos. Misma pagina: operaciones registradas en SEN (Banrep) y MEC (BVC). [extracto de buscador]
- Nodos. La pagina del glosario solo menciona tasas a 1, 5 y 10 anos ("las tasas a 1, 5 y 10 anos"); ese es el resumen del glosario, no la lista completa de la serie. Nodos completos: **No verificado**.
- Betas. La pagina de la serie (segun extracto de buscador de https://banrep.gov.co/es/print/pdf/node/50444) lista: "Tasa cero cupon pesos", "Tasa cero cupon UVR", "Betas TES pesos", "Betas TES UVR", con datos desde enero de 2003. Es decir, Banrep publica betas; si incluye tau o cual es la forma funcional exacta: **No verificado**. Nota de correccion: "El 15 de abril de 2020 se modificaron datos publicados" (betas UVR).
- Pagina "La curva Spot (Cero Cupon)": https://www.banrep.gov.co/es/curva-spot-cero-cupon [extracto de buscador]: "con un proceso de optimizacion el cual busca replicar los precios de mercado" ; "Desde el 4 de Marzo de 2019 se actualizo la serie historica" tras un ajuste metodologico; la informacion es promedio semanal.
- Antecedente regulatorio: Resolucion 1004 de 2002 SFC aprobo a la BVC el modelo Nelson-Siegel para TES clase B tasa fija en pesos y UVR. https://www.superfinanciera.gov.co/publicaciones/1474 [extracto de buscador].
- Capitalizacion (efectiva anual vs continua): ninguna fuente consultada la declara para la serie Banrep. **No verificado.** (Un documento academico sobre futuros de TES usa tasa continua, pero es otro uso: http://www.scielo.org.co/scielo.php?script=sci_arttext&pid=S0123-14722013000200008.)
- Nota metodologica publica: existen paginas descriptivas (arriba) y un Borrador de Economia sobre curva spot con splines (no es la metodologia vigente). No se hallo nota tecnica con formula y convencion de tasas.
- SDMX. Portal: https://suameca.banrep.gov.co/estadisticas-economicas/ ; pagina de servicios web: https://suameca.banrep.gov.co/estadisticas-economicas/webService ; guia tecnica: https://suameca.banrep.gov.co/archivos/webservices/documento_tecnico_ws_consumo_sdmx.pdf [extractos de buscador; no se pudo abrir]. Segun la guia: endpoint `https://totoro.banrep.gov.co/OCDEv1.0/Services/NSIStdV21WsService` (WSDL con `?wsdl`), SOAP y REST (XML), SDMX-ML Generic Data 2.1, agencia "ESTAT", version "1.0", y "Los FLOW_ID disponibles se encuentran descritos en la seccion 5.2" (no vista). La pagina de servicios web lista guias por producto: DTF, agregados monetarios, TRM, IBR, tasa interbancaria, UVR; **no aparecio guia para TES cero cupon ni para tasa de politica** en el extracto. Existencia de dataflow TES cero cupon y de tasa de politica: **No verificado.** Atencion: el endpoint es de un host distinto a suameca, con certificado/estado posiblemente no estandar; confirmar antes de depender.

Implicacion para Atlas: `zero_compounding: effective_annual` NO esta respaldado por fuente oficial hallada (queda como supuesto; tratar como "no verificado" y exponerlo asi en la metodologia). Hay betas publicadas, lo que permite reconstruir mas nodos solo si se confirma la forma NS exacta (tau no confirmado). Aplicar una prueba interna: reconstruir precios de TES con la curva y comparar con la capitalizacion.

---

## A2. Convencion de la tasa de politica (tasa de intervencion) de Banrep

**No verificado** (como "efectiva anual" textual).

Evidencia: los comunicados usan "tasa de interes de intervencion" (p. ej. https://www.banrep.gov.co/es/noticias/junta-directiva/octubre-2005, citada como ejemplo de formula "mantuvo inalteradas sus tasas de interes de intervencion"). La busqueda de la frase "efectiva anual" junto a la tasa de politica no devolvio texto de Banrep que la declare. Se recomienda revisar un comunicado reciente en https://www.banrep.gov.co/es/ (seccion Junta Directiva) y buscar "efectiva anual".

Implicacion para Atlas: tratar la tasa de politica como efectiva anual solo como supuesto documentado (practica de mercado), sin afirmar que Banrep lo declare.

---

## A3-A5. TES Clase B tasa fija y TES UVR: cupon, base, rendimiento, precios, liquidacion

**Parcial:** cupon anual verificado (fuente Banrep/Hacienda indirecta); base 365/365 con anos bisiestos verificada solo para el precio de subasta; rendimiento efectivo anual parcialmente; precio limpio en SEN/MEC solo en fuente secundaria; rezago de liquidacion **No verificado**.

Evidencia:
- Cupon anual: https://www.banrep.gov.co/es/glosario/tes [leido directo]: "Usualmente los TES pagan un cupon anual fijo". Resolucion 3609 de 2022 (Banrep): los TES de tasa fija se componen de principal "y de uno o varios cupones de intereses anuales", periodo vencido. https://www.banrep.gov.co/sites/default/files/reglamentacion/archivos/Resolucion_3609_diciembre_30_2022_1.pdf [extracto de buscador].
- Base 365 y bisiestos: un reglamento de Banrep sobre precio de subasta indica base de conteo "365/365, inclusive para anos bisiestos" (extracto de buscador; documento https://www.banrep.gov.co/sites/default/files/reglamentacion/archivos/bjd_34_2020_0.pdf, por confirmar que sea esa la fuente). Aplica al precio de subasta; para negociacion secundaria en SEN/MEC no se hallo texto primario. Una guia de estudio (AMV) dice dias descontados en base 365: https://www.amvcolombia.org.co/wp-content/uploads/2019/05/Guia-de-Estudio-Renta-Fija.pdf [secundaria, no oficial].
- Rendimiento efectivo anual: fuente secundaria (actualicese) "Se negocian al descuento con tasa efectiva" - no oficial. Primario: **No verificado.**
- Precio limpio/sucio: fuente secundaria afirma que los TES se negocian por precio limpio en BVC y Banrep; primario (reglamento SEN/MEC): **No verificado.** Reglamento SEN: Circular DFV-135 Asunto 97, https://www.banrep.gov.co/sites/default/files/reglamentacion/archivos/ceos_DFV_135_DIC_20_2021_0.pdf (no leido).
- Liquidacion (T+0/T+1): **No verificado.**
- TES UVR: plazo ">= 3 anos", pago en pesos al valor de la UVR vigente (actualicese, secundaria).

Implicacion para Atlas: `coupon_frequency: 1` respaldado (cupon anual, fuentes Banrep); `day_count: 365_no_leap` solo parcialmente respaldado (365/365 para subasta); `yield_convention: effective_annual` y precio limpio: supuestos razonables sin cita primaria; liquidacion no usarla como hecho.

---

## A6. UVR

**Parcial:** definicion y rezago verificados por fuente Banrep (extracto); texto de la Resolucion Externa 13 de 2000 y formula oficial NO leidos.

Evidencia:
- https://www.banrep.gov.co/es/uvr-y-quien-certifica [extracto de buscador]: la UVR "refleja el poder adquisitivo con base en la variacion del IPC durante el mes calendario inmediatamente anterior al mes del inicio del periodo de calculo" y es certificada por Banrep.
- Periodo del 16 de un mes al 15 del siguiente; boletines de la Junta Directiva publican valores diarios, p. ej. https://WWW.BANREP.GOV.CO/sites/default/files/reglamentacion/archivos/bjd_43_2023.pdf [extracto]. Ejemplo (calculo del buscador): 375.8692 (16/10/2024) -> 375.8982 (17/10/2024); razon coincide con 1.0024^(1/31) (inferencia, no formula oficial).
- Formula UVR = UVR15 x (1+i)^(t/d) con i = inflacion mensual del mes anterior: coincide con lo esperado pero **no se pudo confirmar en texto oficial**.
- Serie diaria: publicada por Banrep (portal de estadisticas y servicio SDMX; hay guia de consumo UVR en la pagina de servicios web). Id de serie: No verificado.

Implicacion para Atlas: usar la UVR diaria publicada por Banrep como dato (no recalcularla); documentar la formula como "interpolacion geometrica dentro del periodo 16-15, rezago de un mes de IPC" con verificacion pendiente contra la Resolucion Externa 13 de 2000.

---

## A7. Vigencia de decisiones de tasa

**No verificado.**

Evidencia: calendarios de Banrep indican que la decision se anuncia el dia de la reunion de la Junta; documentos posteriores en dias habiles siguientes (https://www.banrep.gov.co/es/print/pdf/node/65207, extracto). No se hallo texto que fije la vigencia "dia habil siguiente".

Implicacion para Atlas: no asumir vigencia T+1 sin fuente; usar fecha de anuncio, o dejar la tasa vigente por serie publicada por Banrep.

---

## A8. Terminos de uso (para revision de cumplimiento propia; no es asesoria legal)

**Verificado (parcial, via extracto):** Banrep permite reproducir estadisticas con condiciones; DANE exige cita; Hacienda no revisado.

(a) Banrep, Aviso legal: https://www.banrep.gov.co/es/aviso-legal [extracto de buscador; version del 26-nov-2025 mencionada]. La informacion economica estadistica, "sin incluir analisis, adaptaciones, proyecciones, compilaciones, comentarios u opiniones", puede reproducirse o divulgarse libremente con tres condiciones: no alterar el contenido, indicar la fuente y la fecha de consulta. Informacion proveniente de fuentes externas (Bloomberg, Refinitiv) no puede reproducirse. Datos del portal de Datos Abiertos se rigen por sus propios terminos. Uso comercial: no mencionado en el extracto, **No verificado**.
(b) DANE: https://www.dane.gov.co/index.php/terminos-y-condiciones [leido directo]: "Se autoriza el uso, aprovechamiento, transformacion y analisis" con la cita exacta "Fuente: Departamento Administrativo Nacional de Estadistica: www.dane.gov.co".
(c) Ministerio de Hacienda: terminos de reproduccion de informes TES **No verificado** (no se hallo pagina).

Resumen para un sitio educativo gratuito que publica graficos y metricas derivadas (no tablas crudas): citar a Banrep (fuente + fecha de consulta) y a DANE con la formula exacta; indicar que los derivados son de Atlas (las "adaptaciones/analisis" quedan fuera de la autorizacion libre de Banrep, por lo que conviene aclarar que son calculos propios y no datos oficiales, y valorar pedir confirmacion escrita a Banrep); no incluir datos de Bloomberg/Refinitiv; no alterar series republicadas.

Implicacion para Atlas: pie de pagina con atribucion Banrep + DANE y fecha de consulta; no republicar tablas crudas; confirmar con Banrep el estatus de "adaptaciones".

---

## A9. Servicios publicos gratuitos de analitica de la curva TES

**Parcial.**
- Banrep, serie y graficos de tasas cero cupon: https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/640001/deuda_publica_tasas_cero_cupon_tes (grafico/descarga en el portal).
- Banrep, pagina curva spot semanal: https://www.banrep.gov.co/es/curva-spot-cero-cupon .
- Banrep, documentos de la Junta con curvas spot pesos/UVR: https://www.banrep.gov.co/sites/default/files/paginas/amjdtes_jul_2015.pdf (historico).
- BVC, Precia, IRC (Hacienda), corredurias: no verificado si ofrecen graficos gratuitos; no se hallaron paginas concretas.

Implicacion para Atlas: el diferencial viable es analitica derivada (spreads, pendientes, forwards, carry) mas que la curva en si, que Banrep ya publica.
