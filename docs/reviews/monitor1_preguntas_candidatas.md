# Monitor #1 · preguntas candidatas para los tres primeros pronósticos

Fecha de consulta de todo el documento: **2026-10-12**. Semana de trabajo: 12–18 oct 2026.
Análisis educativo, no asesoría de inversión. Sin recomendaciones ni trading.

**Ningún agente ni modelo asignó probabilidades.** El dueño elige tres preguntas y escribe las
probabilidades con `tes-forecast-add`. Este documento no escribió en el ledger de pronósticos ni
tocó `config/`.

Estado del repo al escribir: `main` en `0b05578`, v0.28.0, 31 commits sin push.

## Cómo leer la evidencia

Cada cifra lleva una de estas etiquetas:

- **[primaria]**: página oficial abierta hoy.
- **[buscador]**: extracto de una página oficial leído a través de un buscador, sin abrir la
  página. banrep.gov.co respondió con un control anti-bot y suameca con error de certificado. Es
  una pista fuerte, **no** una verificación: el dueño debe abrir la URL antes de publicar la cifra.
- **[local]**: cálculo exacto sobre el almacén o la analítica sellada de Atlas
  (`analytics/2026-09-25/5b0c1b0a60f37575`, corte 2026-09-25).

Las líneas base de curva usan ventanas solapadas de 27 observaciones (las que hay entre un corte
del 9-oct y el 20-nov-2026, con festivos el 12-oct, 2-nov y 16-nov). En cinco años eso son unas 45
ventanas independientes, con un error cercano a ±7 puntos porcentuales. "Toda" es 2003–2026;
"5 años" son las últimas 1.260 observaciones.

## Lo que hay que saber antes de elegir

1. **Los datos de curva están 10 días hábiles atrasados** (último nodo: 2026-09-25). El monitor
   rechaza más de 5. Hay que refrescar antes de emitir; los niveles `L10`, `S` y `B1` de abajo son
   los del 25-sep y **cambian** al refrescar. El texto final de la pregunta debe llevar el número
   sellado, no la letra.
2. **Emitir el mismo día en que se sella el corte.** `data_cutoff` es el `as_of` de la analítica.
   Si se emite días después, el autor ya vio cierres posteriores al corte (fuga temporal).
3. **Una regla solo compara una serie contra un umbral fijo** (`>`, `>=`, `<`, `<=`). No expresa
   cambios entre fechas, variación anual del IPC, votaciones, subastas, Fed, UST ni TRM.
4. **Con tres pronósticos no hay calibración.** El ledger está vacío (`forecasts.jsonl` no
   existe); el repo exige 20 resueltos para calcular calibración. Línea base 50 % en una binaria:
   Brier 0,5 (definición multiclase del repo, rango 0–2). Persistencia (p=1): 0 si acierta, 2 si
   falla; el repo no la calcula.

## Candidatas

En todas, `--outcomes "Si,No"`: el primer resultado ocurre si la condición se cumple.

### C1 · Tasa de política tras la Junta del 30-oct

- **Texto:** «¿La Junta del Banco de la República subirá la tasa de política en 25 pb o más en su
  reunión del 30-oct-2026, de modo que la tasa vigente el 13-nov-2026 sea ≥ 12,50 %?»
- **Regla:** `{"series":"policy_rate","op":">=","threshold":12.5,"date_rule":"last_on_or_before"}`,
  `--resolves-on 2026-11-13`.
- **Fuente de resolución:** serie Suameca "Tasa de política monetaria"
  (https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/59/tasas_interes_politica_monetaria),
  CSV manual; primera exportación que contenga el 13-nov-2026.
- **Línea base:** persistencia = "No" (12,25 %). En 2026 la Junta movió en 4 de 6 reuniones con
  decisión, siempre al alza [buscador; n=6, un solo ciclo]. El 39,4 % de las ventanas de 30 días
  desde 2016 terminan con tasa distinta [local, solapadas].
- **A favor de "Sí":** alza de 25 pb el 30-sep, a 12,25 % desde el 1-oct [local: almacén, serie
  Suameca, visto 2026-10-05]; votación 4 por +25, 2 por mantener, 1 por +50 [buscador:
  https://www.banrep.gov.co/en/news/board-directors/september-2026]. IPC anual de septiembre
  6,29 %, por encima de agosto 6,24 % [local, anexos DANE]. Inflación implícita 1a 7,08 % al
  25-sep [local, modelo].
- **En contra:** dos votos por mantener en septiembre; la Junta mantuvo en abril y julio
  [buscador]. El comunicado habla de una senda de inflación decreciente en 2027 [buscador].
- **Qué cambiaría la visión:** el IPC no ayuda (sale el 9-nov, después de la decisión); sí las
  minutas ya publicadas el 5-oct, el dato de IPC de EE. UU. del 14-oct y la decisión de la Fed del
  28-oct.
- **Riesgos del Crítico:**
  - BLOQUEA: `policy_rate` se lee del timeseries sellado y se arrastra a las fechas de curva. Si
    se refresca la curva hasta el 13-nov pero el CSV de política quedó viejo, resuelve "No" en
    falso. Mitigación sin código: bajar siempre los dos CSV; verificar que la política tenga
    observación ≥ 3-nov antes de correr `tes-forecast-resolve`.
  - La vigencia esperada es el 3-nov (el 2-nov es festivo); no está verificada la regla de
    vigencia (`METHODS_TES.md`, supuesto 6).
  - Fuga: las minutas del 30-sep y el IPC de septiembre son posteriores al corte del 25-sep.

### C1b · Variante: alza de 50 pb o más (alternativa a C1, nunca ambas)

- **Texto:** igual que C1 con «50 pb o más» y «≥ 12,75 %». Umbral `12.75`.
- **Línea base:** en 2026, 3 de 6 reuniones con decisión tuvieron movimiento ≥ 50 pb (+100, +100,
  +75), pero la última fue +25 [buscador].
- **A favor / en contra:** un solo voto por +50 en septiembre; tres votos por +50 en julio
  [buscador].
- **Riesgos del Crítico:** anidada en C1; base débil. El Crítico sugiere descartarla.

### C3 · IPC de octubre

- **Texto:** «¿El índice IPC total nacional de octubre de 2026 (DANE, base dic-2018 = 100) será
  ≥ 161,30? Se resuelve con la publicación del 9-nov-2026.»
- **Regla:** `{"series":"ipc_index","op":">=","threshold":161.295,"date_rule":"last_on_or_before"}`,
  `--resolves-on 2026-10-31`. La fecha debe ser 2026-10-31: la observación mensual se fecha a fin
  de mes y con una fecha posterior quedaría pendiente para siempre.
- **Significado:** equivale a una variación mensual ≥ ~0,19 %, es decir, a que la anual calculada
  con el índice no baje frente a septiembre (umbral exacto 161,2976) [local].
- **Fuente de resolución:** anexo de índices del DANE, ingesta automática. Calendario: IPC de
  octubre el lunes 9-nov-2026 [primaria:
  https://www.dane.gov.co/index.php/calendario/month.calendar/2026/11/01/-]. Hora no verificada.
- **Línea base:** octubres 2017–2025 con mensual ≥ 0,19 %: 2 de 9 (2022 y 2023); media 0,14 %,
  rango −0,13 a 0,72 [local]. Últimos 12 meses con mensual ≥ 0,19 %: 9 de 12 [local]. Las dos
  bases se contradicen: estacionalidad contra régimen.
- **A favor de "Sí":** mensuales de 2026 altas (ago 0,39; sep 0,37) y anual subiendo desde 5,10 %
  en dic-2025 [local]. El Informe de Política Monetaria de julio espera que la inflación siga
  subiendo en 2026 [buscador].
- **En contra:** octubre es estacionalmente bajo; oct-2025 fue 0,18 % y jul-2026 0,16 % [local].
- **Qué cambiaría la visión:** la encuesta de analistas de octubre (no verificada hoy).
- **Riesgos del Crítico:** las líneas base de 27 observaciones no aplican aquí; la base de
  octubres es n=9 y de otro régimen. El texto debe decir que resuelve el 9-nov. Umbral 161,295
  frente a texto 161,30: equivalente a dos decimales.

### C4 · Nivel del nodo a 10 años

- **Texto:** «¿El nodo cero cupón TES en pesos a 10 años (estimación del Banco de la República)
  estará en o por encima de `L10` % el 20-nov-2026?» `L10` = nivel sellado al emitir
  (provisional 13,06 %, 25-sep).
- **Regla:** `{"series":"cop_10y","op":">=","threshold":<L10>,"date_rule":"last_on_or_before"}`,
  `--resolves-on 2026-11-20`.
- **Fuente de resolución:** Suameca, curva cero cupón TES
  (https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/640001/deuda_publica_tasas_cero_cupon_tes/);
  primera exportación que contenga el 20-nov-2026.
- **Línea base:** termina ≥ inicio a 27 observaciones: 49,4 % (toda) y 60,6 % (5 años) [local].
  Cambio mediano −1 pb y +18 pb.
- **A favor de "Sí":** +73 pb en 21 observaciones y +102 pb en 63 al 25-sep [local]. UST 10 años
  5,24 % el 9-oct frente a 4,96 % el 11-sep [primaria: home.treasury.gov, curva par diaria]. La
  Fed subió 25 pb el 16-sep a 3,75–4,00 % [primaria:
  https://www.federalreserve.gov/newsevents/pressreleases/monetary20260916a.htm].
- **En contra:** el nivel ya está en el percentil 73 de un año; el máximo de 12 meses es 14,75 %
  (19-may-2026) y el mínimo 11,70 % (2-jul-2026) [local]. La base de toda la muestra es una moneda.
- **Qué cambiaría la visión:** decisión del 30-oct, FOMC del 27–28 oct, IPC del 9-nov.
- **Riesgos del Crítico:** BLOQUEA si el texto no lleva el número sellado o si no se refresca (con
  corte 25-sep el horizonte serían ~37 observaciones y la base no vale). La diferencia entre 49,4
  y 60,6 es efecto de régimen. Si Banrep no publica nodo el 20-nov queda pendiente sin vencimiento.

### C5 · Pendiente 10a − 1a

- **Texto:** «¿La pendiente 10a − 1a de la curva cero cupón TES en pesos estará en o por encima
  de `S` pb el 20-nov-2026?» `S` = nivel sellado al emitir (provisional 64 pb).
- **Regla:** `{"series":"slope_10_1","op":">=","threshold":<S>,"date_rule":"last_on_or_before"}`,
  `--resolves-on 2026-11-20`.
- **Fuente de resolución:** la de C4; cálculo exacto de Atlas.
- **Línea base:** termina ≥ inicio a 27 observaciones: 48,6 % (toda) y 45,3 % (5 años) [local].
- **A favor de "Sí":** empinamiento de +46 pb en 21 observaciones y +90 pb en 63 [local].
- **En contra:** un alza de política el 30-oct tiende a subir el nodo de 1 año; hace un año la
  pendiente era 212 pb mayor y viene de aplanarse [local].
- **Qué cambiaría la visión:** el resultado de C1.
- **Riesgos del Crítico:** los de C4. Mismo nodo a 10 años: no elegir junto con C4 y C6.

### C6 · Toque de +50 pb en el nodo a 10 años

- **Texto:** «¿El nodo TES en pesos a 10 años cerrará en `L10 + 0,50` % o más en algún día
  posterior al corte y hasta el 20-nov-2026?»
- **Regla:** `{"series":"cop_10y","op":">=","threshold":<L10+0.50>,"date_rule":"on_or_before"}`,
  `--resolves-on 2026-11-20`.
- **Línea base:** toca +50 pb sobre el inicio en 27 observaciones: 31,1 % (toda) y 50,4 %
  (5 años) [local]. Es la base más inestable: depende de la volatilidad.
- **A favor / en contra:** las de C4; el rango de 12 meses (305 pb) muestra volatilidad alta.
- **Riesgos del Crítico:**
  - BLOQUEA (fuga): si se emite con cierres ya publicados después del corte, el autor ya vio parte
    de la ventana. Solo es válida emitida el mismo día del corte.
  - Huecos en el CSV manual producen "No" en falso; el sistema no controla la completitud de la
    ventana. Revisar `window_observations` en la evidencia.

### C7 · Inflación implícita a 1 año

- **Texto:** «¿La inflación implícita a 1 año (TES pesos frente a UVR, cálculo propio) estará en o
  por encima de `B1` % el 20-nov-2026?» `B1` = nivel sellado al emitir (provisional 7,08 %).
- **Regla:** `{"series":"bei_1y","op":">=","threshold":<B1>,"date_rule":"last_on_or_before"}`,
  `--resolves-on 2026-11-20`.
- **Línea base:** termina ≥ inicio a 27 observaciones: 52,3 % (toda) y 54,3 % (5 años) [local].
- **A favor de "Sí":** +79 pb en un mes; percentil 90 de un año [local].
- **En contra:** está ~0,8 pp por encima de la inflación observada (6,29 %) [local]; rango de 12
  meses 3,75–7,97 % [local].
- **Qué cambiaría la visión:** IPC del 9-nov y decisión del 30-oct.
- **Riesgos del Crítico:** un umbral redondo (7,00) rompería la línea base, por eso se usa el
  nivel sellado. Incluye primas y el rezago de la UVR: no es una expectativa pura. Si falta el
  nodo UVR 1a el 20-nov queda pendiente. Comparte el dato del 9-nov con C3.

### Descartadas: Fed, UST y TRM

No son expresables hoy: no hay serie en el almacén y el ledger no admite resolución manual.
Integrar la TRM (datos.gov.co, conjunto `mcec-87by`, CC BY-SA 4.0, Superfinanciera) sería una
función nueva, fuera del alcance de esta semana. Sirven como evidencia: TRM vigente 3.194,44
(10 al 13-oct-2026) frente a 3.072,27 hace un mes [primaria: datos.gov.co].

## Correlación entre candidatas

- C4, C5 y C6 dependen del mismo nodo a 10 años: como mucho una.
- C1 y C1b están anidadas: nunca ambas.
- C3 y C7 comparten el dato del 9-nov; C1 y C5 comparten la decisión del 30-oct.
- La terna con menos solapamiento es una de política (C1), una de inflación (C3) y una de curva
  (C4, C5 o C6). La elección es del dueño.

## Vacío de subastas (sin simular)

Resultados y cronograma siguen bloqueados por permiso (`config/fixed_income_sources.json`,
entradas `auctions` y `auction_calendar`; `docs/SOURCES_FIXED_INCOME.md`). No se ingirió nada. El
cronograma 2026 existe en https://www.irc.gov.co/deuda-publica/mercado-primario/cronograma-de-subastas,
pero las fechas de octubre y noviembre están dentro de PDF que no se abrieron: **no verificadas**.
Tasas de corte y montos adjudicados recientes: **no verificados**. Ninguna candidata depende de
subastas.

## No verificado hoy

- Comunicados, votaciones y minutas de Banrep (solo [buscador]):
  https://www.banrep.gov.co/es/banco/junta-directiva/comunicados y https://www.banrep.gov.co/es/minutas
- Fecha de las minutas de octubre (el repo dice 5-nov).
- Meta de inflación, pronóstico del equipo técnico y encuesta de analistas de octubre:
  https://suameca.banrep.gov.co/estadisticas-economicas/#/encuestas
- Boletines IPC de agosto y septiembre (los PDF no se pudieron leer; las cifras salen de los
  anexos ya ingeridos).
- Términos de uso de datos del Tesoro de EE. UU. y TRM de Banrep.

Diferencia menor detectada: la anual de agosto guardada del DANE es 6,24 %; la analítica muestra
6,25 % al recalcular con el índice redondeado a dos decimales.

## Pendientes humanos

1. Bajar los dos CSV de Suameca (curva con las seis series; tasa de política) y dejarlos en
   `.atlas-runtime\fixed-income\inbox\`. Separador `;`, sin abrirlos ni guardarlos con Excel.
2. Correr el ciclo semanal: aplicación Atlas → Trabajos → «Ciclo semanal TES» → Correr. Revisar
   `errors` e `inbox.skipped` en el registro: `tes-update` termina bien aunque falle una fuente.
3. El mismo día, elegir tres preguntas, reemplazar `L10`, `S` o `B1` por el número sellado y
   emitirlas:
   `.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime tes-forecast-add --question "<texto>" --outcomes "Si,No" --probabilities "<P_SI>,<P_NO>" --resolves-on <fecha> --rule-json '<regla>'`
   En PowerShell 5.1 las comillas dobles del JSON necesitan escape (`\"`); este comando no se
   probó porque escribiría en el ledger.
4. Volver a correr el ciclo para que el monitor y el paquete incluyan los pronósticos.
5. Reconfirmar en banrep.gov.co las cifras marcadas [buscador] antes de citarlas en público.
6. Firmar o corregir `config/tes_conventions.json` (sigue `verified: false`). Preguntas abiertas:
   capitalización de las tasas cero (efectiva anual o continua; ~89 pb de diferencia), convención
   de la tasa de política, base de días y rendimiento en secundario, τ de Nelson-Siegel, fecha de
   vigencia de las decisiones.
7. `config/tes_publication.json`: la revisión figura hecha por decisión del dueño (2026-10-08);
   sigue pendiente la respuesta escrita de Banrep. ¿Se envió la consulta? Revertir si responde no.
8. `config/tes_instruments.json` sigue vacío. Por instrumento faltan: ISIN, nemotécnico, cupón,
   vencimiento, moneda, URL de la fuente, fecha de consulta y quién verificó. Cupón y vencimiento:
   "Emisiones vigentes" en https://www.irc.gov.co/deuda-publica-interna. No se halló página
   oficial con ISIN y nemotécnico. No bloquea el monitor #1.
9. Borrar la copia de un PDF de MinHacienda que la herramienta de consulta guardó fuera del repo
   (carpeta `tool-results` de la sesión de Claude).
10. Publicar en ColPulse y en LinkedIn (acción humana).

## Tiempo estimado

| Paso | Minutos |
|---|---|
| Descargar dos CSV y dejarlos en la bandeja | 5–10 |
| `tes-weekly` (catálogo declara 4 min; los pasos locales tardaron ~16 s el 7-oct) | 1–4 |
| Revisar registro y monitor | 5–10 |
| Resolver y publicar | 5–10 |
| **Semana normal** | **16–34** |
| Solo esta semana: elegir tres preguntas y emitirlas | +15–20 |

No hay historial de corridas `tes-*` en `.atlas-runtime\jobs`: la estimación es de catálogo más
una sola corrida observada. Conviene anotar el tiempo real de esta semana.
