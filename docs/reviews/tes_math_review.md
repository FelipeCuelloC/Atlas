# Revisión matemática TES (rol R, independiente)

Alcance: pruebas de respuesta conocida en `tests/test_tes_known_answers.py`, escritas **antes**
de ver la implementación y sin leer `src/atlas_finance/fixed_income/analytics/`. Única fuente de
nombres, firmas y unidades: `docs/contracts/tes_artifacts.md` y `config/tes_conventions.json`.
Cada valor esperado se derivó a mano y se recalculó con un script de aritmética aparte que no
importa el paquete bajo prueba.

Estado: las pruebas no se han ejecutado contra la implementación real. Sí se comprobó que el
archivo es coherente consigo mismo (206 casos en verde contra una implementación de referencia
propia, desechable, fuera del repositorio) y que pasa `ruff check` con línea de 100.

## 1. Comprobaciones, fórmula y valor esperado

Tasas en decimal, precios por 100, rendimiento efectivo anual salvo que se indique.

| # | Comprobación | Fórmula | Esperado |
|---|---|---|---|
| 1 | DF efectivo anual | `(1+r)^-t` | DF(10 %, 5) = 1/1,61051 = 0,620921323059155 |
| 1 | DF continuo | `exp(-r t)` | DF(10 %, 5) = 0,6065306597126334 |
| 1 | Inversa | `DF^(-1/t) - 1`; `-ln(DF)/t` | DF 0,5 a 10 años: 7,17734625 % y 6,93147181 % |
| 2 | Cero 5a al 10 % | `100/1,1^5` | 62,0921323059155 |
| 2 | Riesgo del cero | Mac = T; mod = T/(1+y); conv = T(T+1)/(1+y)² | 5; 4,545454545; 24,79338843 |
| 2 | DV01 del cero | `mod · P / 10000` | 0,02822369650268886 |
| 2 | `dv01_bump` | diferencia finita de 1 pb | igual a DV01 con tolerancia `1,1 · 0,5e-8 · C · P` |
| 3 | Par 5a 10 % al 10 % | `c = y ⇒ P = 100` | sucio = limpio = 100; causado 0 |
| 3 | Macaulay del par | `(1+y)/y · (1 − (1+y)^-n)` | 4,169865446349293 |
| 3 | Modificada / convexidad | `Mac/1,1`; `Σ t(t+1)CF(1+y)^-(t+2)/P` | 3,790786769; 19,36834238 |
| 4 | 8 % a 10a al 10 % | `8·a₁₀ + 100·1,1^-10` | 87,71086578859058; Mac 7,043945555; conv 56,14347472 |
| 4 | 12 % a 10a al 10 % | `12·a₁₀ + 100·1,1^-10` | 112,2891342114093; Mac 6,536466820; conv 50,17511006 |
| 5 | 10 % a 4,5 años al 10 % | flujos en 0,5…4,5 | sucio = 100·√1,1 = 104,88088481701516 |
| 5 | Causado y limpio | `cupón × 0,5`; `sucio − causado` | 5; 99,88088481701516 |
| 5 | Riesgo fuera de fecha | sobre precio sucio | Mac 3,669865446; mod 3,336241315; conv 15,71556102; DV01 0,034990794 |
| 6 | Semestral 10 % a 2a al 10 % EA | `5/1,1^0,5 + 5/1,1 + 5/1,1^1,5 + 105/1,1²` | 100,42354785602197 (no 100) |
| 6 | Mismo bono al 10,25 % EA | `1,05² − 1` | 100 |
| 6 | Riesgo semestral | `mod = Mac/(1+y)`, no `/(1+y/2)` | Mac 1,861950860; mod 1,692682600; conv 4,522825110 |
| 6 | Semestral 8 % a 2,25a al 12 % | flujos en 0,25…2,25 | sucio 94,90655691898557; causado 2; limpio 92,90655691898557 |
| 7 | Ida y vuelta | `yield_from_price(price_from_yield(y).clean) = y` | 9 bonos × 5 tasas, tolerancia 1e-8 |
| 8 | 1a4a con y1 = 10 %, y5 = 12 % | `(1,12^5/1,10)^(1/4) − 1` | 12,50565619514188 % |
| 8 | 5a5a con y5 = 12 %, y10 = 13 % | `1,13²/1,12 − 1` | 14,008928571428547 % |
| 8 | Identidad | `DF(1)·DF_fwd(1→5) = DF(5)` | exacta a 1e-12 |
| 8 | Nodos del ejemplo | 12,42 / 12,90 / 13,06 | 1a4a 13,0203199 %; 5a5a 13,2202267 %; 1a9a 13,1313356 % |
| 9 | Inflación implícita | `(1+n)/(1+r) − 1` | 7,076864463 %; 6,029301277 %; 6,020255064 % |
| 9 | Tasa real | `(1+n)/(1+π) − 1` | 12,25 contra 6,24 → 5,657003012 % |
| 9 | Implícita forward 5a5a | forward nominal contra forward real | 6,0112096221 % (igual por las dos rutas) |
| 10 | NS, fórmula | `b0 + b1·(1−e^-x)/x + b2·((1−e^-x)/x − e^-x)` | t=4, τ=2, β=(0,13; −0,02; 0,01) → 0,12432332358381694 |
| 10 | NS exacto | sistema 3×3 | reproduce 1, 5 y 10 a 1e-10 para τ ∈ {0,5; 1; 2; 3; 5} |
| 10 | Betas sobre nodos COP, τ = 2 | solución del 3×3 | (0,1322876608; −0,0108317584; 0,0024182340); z(3) = 12,739060 % |
| 10 | Curva plana | — | β = (nivel, 0, 0); `interp_zero` = nivel en ambos métodos |
| 10 | Lineal | punto medio | z(3) = 12,66 %; z(7,5) = 12,98 %; z(2) = 12,54 % |
| 10 | Extrapolación | — | `ValueError` en 0; 0,5; 0,999; 10,001; 30 |
| 11 | Tasa par, curva plana | `(1−v^n)/Σv^i = r` | igual a la tasa plana |
| 11 | Tasa par, curva `8 % + 0,5 %·t` | `(1−DF(5))/ΣDF(i)` | 10,301427983932886 % |
| 11 | Bono con ese cupón | `price_from_curve` | 100 |
| 11 | Tasa par con ceros continuos | `e^r − 1` | r = ln 1,1 → 10 % |
| 12 | Curva plana contra rendimiento | — | `price_from_curve = price_from_yield` |
| 13 | Percentil sin empates | proporción ≤ valor × 100 | sobre 1…10: 0,5→0; 2,5→20; 5,5→50; 9,5→90; 11→100 |
| 13 | z | `(x − media)/desv.` | z(12) = 2,263009527 (poblacional) o 2,146879342 (muestral) |
| 14 | PCA de un factor | covarianza de `s·f + ruido` | primer componente > 0,99; cargas ∝ (1, 2, 3)/√14; suma 1; n = 500 |
| 15 | Choque | `nodo + pb/10000` | 0,1242 + 100 pb = 0,1342; 0,1306 − 25 pb = 0,1281 |

Tolerancia de `dv01_bump`: por Taylor, un movimiento de 1 pb a un solo lado difiere del DV01
analítico en `h²·C·P/2 = 0,5e-8·C·P` y uno centrado solo en O(h³). Se admite 10 % sobre esa cota,
de modo que cualquier variante legítima pasa y un error de fórmula no.

## 2. Ambigüedades del contrato (preguntas para el dueño, de mayor a menor impacto)

1. **Unidad de `nodes` en `apply_shock`.** La regla común dice decimales dentro de Python, pero
   `snapshot.nodes` y `Panel.values` están en porcentaje. ¿La función recibe decimales
   (`+ pb/10000`) o porcentaje (`+ pb/100`)? La prueba asume decimales. Tampoco se dice qué pasa
   con un plazo que no aparece en `shock_bp` (¿sin cambio o error?) ni si las llaves son
   `float` o texto (`"1"` en el JSON).
2. **Significado de `frequency` con rendimiento efectivo anual.** Se asumió cupón por periodo
   `100·cupón/f` y descuento `(1+y)^-t`. Con eso un bono semestral con cupón = rendimiento
   **no** vale 100. ¿Es lo que se quiere, o el cupón es efectivo anual repartido
   (`(1+c)^(1/f) − 1`)? ¿O el rendimiento pasa a nominal al cambiar la frecuencia?
3. **Interés causado.** Se asumió lineal en la fracción transcurrida del periodo y que siempre
   existe un cupón previo completo (un bono anual a 0,5 años causa medio cupón). ¿Vale también
   para primer cupón corto o largo?
4. **Precio usado en riesgo.** El contrato escribe `/ precio` en la convexidad sin decir cuál.
   Se asumió sucio para Macaulay, modificada, convexidad y DV01. ¿Confirmado?
5. **`dv01_bump`.** No se define si es hacia arriba, hacia abajo o centrado, ni si mueve el
   rendimiento o la curva. La prueba acepta las tres variantes sobre el rendimiento.
6. **`zscore`.** No se dice si la desviación es poblacional o muestral. La prueba acepta ambas;
   conviene fijarla, porque `z_1y` con unas 250 observaciones cambia poco pero no cero. Falta
   definir el resultado con desviación cero o historia vacía (¿`NaN`, `None`, error?).
7. **`percentile_rank`.** Regla de empates abierta (≤, <, rango medio). Solo se prueban valores
   sin empate. Con tasas publicadas a dos decimales los empates son frecuentes, así que la
   regla sí mueve `pctile_*`. ¿El valor del día cuenta dentro de su propia historia?
8. **`pca`.** No se dice si es sobre covarianza o correlación, si las cargas van por filas o
   por columnas, si se normalizan, qué signo llevan, ni si `n` cuenta solo filas completas. La
   prueba asume covarianza, fila 0 = primer componente, y compara vectores unitarios salvo
   signo. Con matriz de correlación la prueba de cargas fallaría sin que haya error numérico.
9. **`interp_zero` lineal.** ¿Lineal en la tasa cero (asumido) o en `ln DF`? Cambia los
   forwards entre nodos.
10. **Nelson-Siegel.** ¿El ajuste es sobre las tasas efectivas tal como se publican (asumido)
    o sobre su equivalente continuo? Forma asumida: la de Diebold-Li con un solo τ en años.
11. **`par_yield`.** Solo admite años enteros y cupón anual; no recibe `frequency`. Con
    `compounding="continuous"` se asumió que cambia cómo se descuenta con `zero_fn` y que el
    resultado sigue siendo un cupón anual simple.
12. **Curva por debajo de 1 año.** `interp_zero` falla fuera de [1, 10], pero un bono a 4,5
    años tiene un flujo en 0,5 y el roll a 3 meses de un bono de 1 año necesita la tasa a 0,75.
    ¿Cómo valora `price_from_curve` esos flujos? ¿Se ancla el tramo corto en la tasa de
    política, se deja `null` con bandera, o se extrapola plano?
13. **`yield_from_price`.** Sin tolerancia, sin rango de búsqueda y sin comportamiento definido
    para precios imposibles. La prueba exige 1e-8 en tasa.
14. **Orden de `cashflows`** y si un cero devuelve cupones de valor 0. La prueba ordena y
    descarta flujos nulos.
15. **`forward_rate`** con `years_b ≤ years_a`: comportamiento sin definir.
16. **`butterfly`.** Sin fórmula ni signo (¿`2·5a − 1a − 10a`?).
17. **Compuesto no reconocido** en `discount_factor`: ¿`ValueError`? No se prueba.

## 3. Convenciones que importan para TES (preguntas abiertas, no hechos verificados)

El propio archivo de convenciones dice `verified: false`. Nada de lo siguiente se afirma como
convención del mercado colombiano; son los puntos que el dueño debe confirmar con la metodología
oficial antes de publicar.

- **Capitalización de las tasas cero publicadas.** ¿La curva cero cupón de la fuente está en
  efectiva anual, continua o nominal? Si fuera continua y se lee como efectiva, 13,06 % continuo
  equivale a 13,95 % efectivo: unos 89 pb de diferencia en nivel, que se propaga a forwards,
  tasas par e inflación implícita. Es la decisión de mayor impacto.
- **Base de conteo de días (`365_no_leap`).** Ninguna función del contrato recibe fechas, solo
  años como `float`, así que hoy la base no interviene en la analítica. ¿Dónde se convierte
  fecha a años y con qué regla el 29 de febrero? Sin eso, `day_count` es una etiqueta.
- **Cupón anual.** ¿Todos los TES de la muestra pagan cupón anual? Si alguno no, ver punto 2
  de la sección anterior.
- **Cotización limpia o sucia.** ¿El mercado cotiza tasa, precio limpio o precio sucio?
  `yield_from_price` recibe limpio y la API devuelve ambos; conviene decir cuál es el dato de
  entrada típico del usuario.
- **Liquidación.** ¿"Años hasta el vencimiento" se mide desde la fecha de negociación o desde
  la de cumplimiento (t+0, t+1…)? Mueve el causado y el rendimiento de bonos cortos.
- **Tasa de política.** ¿Su convención es efectiva anual sobre 365 días? ¿Es comparable sin
  ajuste con el nodo de 1 año (`spread_1y_policy`) y con `bei_1y` (`real_policy_ex_ante`
  mezcla una tasa a un día con una expectativa a un año)?
- **Indexación UVR y rezago.** La UVR sigue al IPC con rezago. ¿La inflación implícita se
  presenta como diferencia Fisher de curvas cero sin ajustar por rezago, estacionalidad ni
  prima de liquidez o de riesgo de inflación? Si es así, `bei_1y` es el más sensible (el
  rezago pesa más en plazos cortos) y habría que decirlo junto a la cifra. Calificarla de
  `exact` es correcto solo como aritmética; como lectura de expectativas depende de supuestos.
- **`real_policy_ex_post`.** Usa la variación anual del IPC ya ocurrida. ¿Se alinea la fecha
  del IPC con la de la tasa, sabiendo que el IPC se publica con rezago?
- **Qué significa "carry" sin tasa repo.** `carry_roll` devuelve `carry_bp` sin tasa de fondeo
  en el contrato. Opciones para decidir: (a) rendimiento menos tasa de política como
  aproximación del fondeo; (b) solo el rendimiento corrido, sin financiar; (c) `null` con
  bandera. Falta también la unidad: ¿pb de rendimiento o pb de retorno sobre precio? ¿El roll
  supone curva sin cambios (asumido habitual) y con cuál interpolación? Para horizontes que
  llevan el plazo por debajo de 1 año no hay curva (punto 12).
- **Qué soporta un Nelson-Siegel de tres nodos.** Con tres parámetros, tres nodos y τ fijo el
  ajuste es exacto: no hay residuos, ni grados de libertad, ni medida de bondad de ajuste, y τ
  no se estima sino que se elige. Entre nodos la curva es una forma supuesta, no un dato; los
  resultados cambian con τ (en el ejemplo, z(3) va de 12,7320 % a 12,7391 % entre τ = 1 y
  τ = 2, y β2 cambia de signo). Puede sostener: una interpolación suave marcada como `model`
  y la comparación NS contra lineal como banda de incertidumbre. No puede sostener:
  extrapolar fuera de [1, 10], leer los betas como nivel, pendiente y curvatura estimados,
  forwards instantáneos, ni detectar bonos caros o baratos. ¿Se publica la sensibilidad a la
  rejilla de τ (`ns_tau_grid_years`) junto a cada cifra `model`?
- **Tasa par y bonos par.** Son bonos hipotéticos sobre una curva interpolada; su duración y
  DV01 no son los de ningún TES en circulación. ¿Queda claro en la interfaz?

## 4. Observaciones sobre el texto del contrato

- No se encontró ninguna fórmula matemáticamente incorrecta. La convexidad
  `Σ t(t+1)·CF·(1+y)^-(t+2) / precio` es la segunda derivada del precio respecto al rendimiento
  efectivo anual dividida por el precio, y vale también con tiempos fraccionarios y con
  `frequency ≠ 1`; solo falta decir que el precio es el sucio.
- La frase "con cupón anual en fecha de cupón, `accrued` es 0" es cierta para cualquier
  frecuencia en fecha de cupón; redactada así sugiere que es propia del cupón anual.
- En el ejemplo de `snapshot.json`, `as_of` es 2026-09-25 y `policy_rate.date` es 2026-10-04,
  posterior al corte (y domingo). Si es ilustrativo, conviene corregirlo; si refleja el
  comportamiento, es información del futuro dentro de una foto con fecha de corte.
- Los forwards e implícitas figuran como `exact`. Son aritmética exacta **dada** la
  capitalización supuesta; mientras `verified` sea `false` dependen de un supuesto.
- Los números de `par_bonds` y `scenarios` del ejemplo son plausibles como orden de magnitud
  (par 5a al 12,87 %: Macaulay ≈ 3,98; modificada ≈ 3,53; DV01 ≈ 0,035).

## 5. Resultado tras ejecutar contra la implementación

