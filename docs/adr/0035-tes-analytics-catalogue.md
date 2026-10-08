# ADR 0035 · Analítica TES, catálogo y exportación a ColPulse

Fecha: 2026-10-07. Estado: aceptado para v0.28. Amplía el Hito 2 de ADR 0033.

## Contexto

El Hito 1 dejó datos oficiales con procedencia, pero ninguna analítica: tres nodos de la curva
en una tabla. El dueño aprobó convertir Atlas en un catálogo de análisis de TES de un solo
autor, gratuito y con fuentes públicas, y decidió que la vitrina pública sea ColPulse
(`colpulse.online`) en lugar de un sitio propio.

## Decisión

- **Datos.** Las series UVR entran con un formato nuevo (`tes_uvr_csv`); `parse_tes` y
  `PARSER_VERSION` no cambian, para que `replay` siga verificando el historial. Bandeja de
  entrada (`fixed-income/inbox/`) para las exportaciones manuales. Calendario hábil por regla de
  la Ley 51 de 1983 más cierres observados (`config/co_market_closures.json`), rotulado como
  calendario legal por regla. La fuente SDMX de política queda con `auto: false`.
- **Analítica** (`fixed_income/analytics/`): curva, forwards, inflación implícita, tasa real,
  percentiles, componentes principales, bonos (precio, duración, convexidad, DV01), carry y
  roll-down, sensibilidad y estudio de eventos. Cada cifra se rotula publicada, exacta o modelo.
  Ningún insumo posterior al corte. Artefactos sellados e idempotentes.
- **Convenciones** en `config/tes_conventions.json`, con `verified: false` hasta que el dueño las
  confirme contra metodología oficial; mientras tanto todo artefacto lleva `conventions_unverified`.
- **Catálogo** (`fixed_income/catalog/`): once productos, cada instancia con sobre común, hash y
  ledger encadenado. Una corrección es una instancia nueva que reemplaza a la anterior.
- **Pronósticos** (`fixed_income/forecasts.py`): probabilidades ingresadas por el dueño, solo por
  consola; resolución automática con evidencia; Brier multiclase.
- **Publicación** (`fixed_income/publish/`): monitor de una página y tarjeta en SVG sellado, PNG y
  PDF con Edge sin interfaz, y paquete de exportación para ColPulse. Atlas no genera sitio propio.
  Sin revisión registrada en `config/tes_publication.json`, todo sale como borrador privado y la
  exportación pública se rechaza.
- **Motor.** Comandos `tes-*`, trabajos `tes-update`, `tes-build`, `tes-monitor`, `tes-export` y
  `tes-weekly`, y API `/api/tes/…` que lee solo archivos sellados. Los módulos heredados siguen
  congelados; `config/project_focus.json` no cambia.
- **Tareas programadas heredadas.** Las tres tareas de Windows fallaban cada noche por el
  congelamiento. El dueño aprobó desactivarlas; no se eliminan.
- **Laboratorio.** No se reorienta ahora. Tras el Hito 3 se evaluará un trabajo `tes-studies` con
  lista pre-registrada.

## Verificación

Pruebas de respuesta conocida escritas por un revisor independiente antes de ver el código
(`tests/test_tes_known_answers.py`, 206 casos) y revisión de convenciones contra fuentes
oficiales (`docs/reviews/`). Métodos y supuestos en `docs/METHODS_TES.md`.

## Límites

Tres nodos por curva; lo demás es interpolación y se rotula modelo. Sin precios negociados no
hay caro/barato por bono. Una sola vintage de datos. La composición de las tasas cero, la base
de días del mercado secundario y el plazo de liquidación no están verificados. Nada es una
recomendación: `recommendation: null`, `investment_ready: false`, `live_trading: false`.
