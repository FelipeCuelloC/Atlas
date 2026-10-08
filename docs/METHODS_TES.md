# Metodología del monitor TES

Análisis educativo, no asesoría de inversión. Sin recomendaciones, sin órdenes, sin operación en
vivo. Cada sección corresponde a un producto del catálogo (`config/tes_catalog.json`) y su
`method_ref` apunta al ancla de este documento. Las etiquetas de exactitud son tres:
**publicado** (dato de la fuente), **exacto** (aritmética sobre datos publicados) y **modelo**
(depende de interpolación o supuestos).

Datos de entrada: curva cero cupón TES en pesos y UVR a 1, 5 y 10 años (Banco de la República),
tasa de política (Banco de la República) e índice IPC (DANE). Tasas en porcentaje en los
artefactos; cambios en puntos básicos (pb). Todas las cifras llevan la advertencia de la sección
"Supuestos sin verificar".

<a id="curva"></a>
## Curva

- **Pregunta:** ¿dónde está la curva y cómo se movió frente a hace una semana, un mes y un año?
- **Fórmulas:** pendiente 10a−1a = (z10 − z1)·10⁴ pb (también 10a−5a y 5a−1a); mariposa =
  (2·z5 − z1 − z10)·10⁴ pb; cero 1a − política = (z1 − política)·10⁴ pb. Entre nodos se usa
  Nelson-Siegel con τ fijo (2 años) ajustado de forma exacta a los tres nodos.
- **Publicado:** los seis nodos. **Exacto:** pendientes, mariposa y spread. **Modelo:** todo lo
  que se lee entre nodos.
- **Límites:** con tres parámetros, tres nodos y τ elegido no hay residuos ni grados de libertad;
  los betas no son nivel, pendiente y curvatura estimados. La sensibilidad a τ (1, 2 y 3 años) se
  publica en el producto. No se extrapola fuera de 1–10 años.

<a id="forwards"></a>
## Forwards

- **Pregunta:** ¿qué tasa a futuro está implícita en los nodos en pesos?
- **Fórmula:** f(a,b) = ((1+z_b)^b / (1+z_a)^a)^(1/(b−a)) − 1, para 1a×4a, 5a×5a y 1a×9a.
- **Exacto**, dado el supuesto de capitalización efectiva anual.
- **Límites:** es una tasa implícita; no es un pronóstico ni descuenta prima por plazo.

<a id="inflacion-implicita"></a>
## Inflación implícita

- **Pregunta:** ¿qué inflación iguala un TES en pesos con uno en UVR al mismo plazo?
- **Fórmula:** (1+nominal)/(1+real) − 1 en 1, 5 y 10 años, y la forward 5a×5a obtenida de los
  forwards nominal y real.
- **Exacto** como aritmética. **Límites:** como lectura de expectativas incluye primas de
  liquidez y de riesgo de inflación y no corrige el rezago de indexación de la UVR (pesa más en
  el plazo de 1 año) ni la estacionalidad.

<a id="tasa-real"></a>
## Tasa real

- **Pregunta:** ¿cuál es la tasa de política real, esperada y observada?
- **Fórmula:** (1+política)/(1+π) − 1 con π = inflación implícita a 1 año (ex ante) o IPC anual
  (ex post). El IPC mensual se usa 15 días después de su fecha para no mirar al futuro.
- **Exacto.** **Límites:** la ex ante compara una tasa a un día con una expectativa a un año; la
  ex post usa un IPC ya ocurrido y publicado con rezago.

<a id="percentiles"></a>
## Percentiles

- **Pregunta:** ¿qué tan alta o baja está cada métrica frente a su historia?
- **Fórmula:** rango percentil y z-score contra las últimas 252 observaciones (1 año), 1260 (5
  años) y toda la muestra, incluyendo el valor del día. Cambios a 5, 21 y 252 observaciones, en pb.
- **Exacto** sobre la muestra cargada. **Límites:** la historia es la versión actual de la serie,
  no lo que se conocía en cada fecha; con tasas publicadas a dos decimales hay empates y la regla
  de empates mueve los percentiles; la elección de ventana es arbitraria.

<a id="pca"></a>
## PCA

- **Pregunta:** ¿cuánto del movimiento diario de la curva es nivel, pendiente y curvatura?
- **Método:** componentes principales de la covarianza de los cambios diarios (pb) de 1a, 5a y 10a.
- **Exacto.** **Límites:** con tres nodos, tres componentes explican el 100 % por construcción;
  el signo de las cargas es arbitrario; no es una descomposición de la curva completa.

<a id="carry-roll"></a>
## Carry y roll

- **Pregunta:** para un bono par hipotético, ¿cuáles son su duración y su DV01, y cuánto aportan
  carry y roll si la curva no cambia?
- **Fórmulas:** tasa par = (1 − DF(n)) / Σ DF(i) sobre la curva modelada; duración de Macaulay y
  modificada, convexidad Σ t(t+1)·CF·(1+y)^−(t+2) / precio sucio y DV01 por 100 de nominal y 1 pb.
  Carry = cupón devengado en el horizonte; roll = cambio del precio limpio al envejecer el bono
  sobre la curva sin cambios; ambos en pb del precio sucio inicial.
- **Modelo.** **Límites:** son bonos hipotéticos, no un TES en circulación; el carry no descuenta
  tasa de fondeo; cuando el plazo envejecido queda por debajo de 1 año no hay curva y el valor es
  `null` con bandera; la interpolación entre nodos es supuesta.

<a id="sensibilidad"></a>
## Sensibilidad

- **Pregunta:** ¿cuánto cambia el precio de un bono par ante choques de curva?
- **Método:** choques paralelos (±25, ±50, ±100 pb), de pendiente con pivote en 5a y de un solo
  nodo; se reajusta Nelson-Siegel y se revalúa el bono completo.
- **Modelo.** **Límites:** un choque de un solo nodo depende de la forma interpolada; no hay
  probabilidades asociadas a los escenarios.

<a id="eventos-banrep"></a>
## Eventos del Banco de la República

- **Pregunta:** ¿qué viene (Junta, minutas, IPC) y cómo reaccionó históricamente la curva?
- **Método:** calendario con fechas explícitas de las fuentes; estudio de eventos con las fechas
  en que la serie diaria de la tasa de política cambia, con ventanas de 1, 5 y 21 observaciones y
  estadístico t de Newey-West.
- **Límites:** la fecha usada es la efectiva en la serie, no la de anuncio, así que los movimientos
  anticipados no se capturan; los ciclos de alzas o recortes solapan ventanas; asociación no es
  causalidad; no se infiere la hora de publicación.

<a id="monitor-semanal"></a>
## Monitor semanal

- **Pregunta:** resumen de una página de curva, métricas clave, riesgos, eventos y pronósticos.
- **Composición:** usa solo el análisis sellado más reciente; cada cifra conserva su etiqueta de
  exactitud. Se rechaza si los datos tienen más de `stale_business_days` días hábiles (5) salvo
  que se pida explícitamente, y entonces se estampa "DATOS ATRASADOS n días hábiles".
- **Publicación:** mientras `config/tes_publication.json` no registre la revisión de reutilización
  de datos del Banco de la República, la página y la tarjeta llevan "BORRADOR PRIVADO" y la
  exportación a ColPulse sale como `draft`. El PNG y el PDF se generan con Microsoft Edge si está
  disponible; sus hashes van en `raster.json` (no son deterministas byte a byte).
- **Límites:** ver "Qué no dice este monitor" en la propia página.

<a id="pronosticos"></a>
## Pronósticos

- **Pregunta:** ¿qué probabilidades asignó el autor y qué tan bien calibradas resultaron?
- **Método:** las probabilidades las escribe una persona; Atlas no las genera. Cada pronóstico
  fija una regla (serie, operador, umbral, regla de fecha) y un corte de datos. Se resuelve solo
  después de su fecha y solo con datos fechados en o antes de ella; si los datos no están, sigue
  pendiente. Puntaje: Brier multiclase Σ(p − 1[ocurrió])², entre 0 y 2, y log-loss con
  probabilidad mínima de 10⁻⁶; referencia con probabilidades uniformes (K−1)/K.
- **Límites:** con pocas resoluciones el puntaje no distingue habilidad de suerte; la calibración
  solo se calcula con 20 o más resueltos.

## Supuestos sin verificar

`config/tes_conventions.json` tiene `verified: false`. Estado según
`docs/reviews/tes_conventions_research.md` (consulta del 2026-10-07; las citas de buscador no se
leyeron directamente) y `docs/reviews/tes_math_review.md`:

1. **Capitalización de las tasas cero (efectiva anual): no verificada.** Ninguna fuente consultada
   la declara. Es la decisión de mayor impacto: si la serie fuera continua, 13,06 % equivale a
   13,95 % efectivo (unos 89 pb) y el error se propaga a forwards, tasas par e inflación implícita.
2. **Nodos de la curva:** el glosario del Banco de la República menciona 1, 5 y 10 años; la lista
   completa de nodos de la serie **no está verificada**. Hay betas publicadas, pero la forma
   Nelson-Siegel exacta y τ **no están verificados**; τ aquí es una elección.
3. **Tasa de política efectiva anual: no verificada** (práctica de mercado, no cita oficial). Su
   comparación directa con el nodo de 1 año y con la inflación implícita a 1 año es un supuesto.
4. **Cupón anual:** respaldado por fuentes del Banco de la República. **Base 365/365:** respaldada
   solo para el precio de subasta; para negociación secundaria no se halló texto primario.
   **Rendimiento efectivo anual, precio limpio y liquidación (T+0/T+1): no verificados.**
5. **UVR:** definición y rezago de un mes de IPC respaldados por un extracto; la fórmula oficial
   no se leyó. La inflación implícita no corrige rezago ni primas.
6. **Vigencia de las decisiones de tasa: no verificada**; el monitor usa la fecha efectiva de la
   serie.
7. **Reutilización de datos:** el aviso legal del Banco de la República permite reproducir
   estadísticas con fuente y fecha de consulta, pero deja fuera "análisis, adaptaciones,
   proyecciones, compilaciones"; los derivados de Atlas son cálculos propios y la autorización
   expresa está **pendiente** (compuerta de publicación en `false`). DANE exige la cita textual
   "Fuente: Departamento Administrativo Nacional de Estadística: www.dane.gov.co". Las condiciones
   de MinHacienda no permiten presumir permiso.
8. **Decisiones de método abiertas en la revisión matemática:** regla de empates y desviación
   (poblacional o muestral) de percentiles y z-score; PCA sobre covarianza; interpolación lineal
   en tasa; curva por debajo de 1 año (por eso algunos roll son `null`); carry sin tasa de fondeo;
   significado de "frecuencia" con rendimiento efectivo anual.
9. **Calendario:** el calendario es legal por regla, no el oficial de sesiones del mercado; las
   ausencias de días hábiles son candidatos, no sesiones perdidas comprobadas.
10. **Catálogo de instrumentos:** `config/tes_instruments.json` está vacío a propósito; ningún TES
    individual se llena de memoria y no hay cierre negociado público verificado para esta
    integración.
