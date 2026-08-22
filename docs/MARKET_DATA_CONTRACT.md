# Contrato de datos de mercado

## Proveedores aprobados

Tiingo EOD es el proveedor predeterminado del piloto. Su plan Starter para individuos ofrece
histórico amplio, 500 símbolos únicos al mes, 50 solicitudes por hora y 1.000 por día sin costo.
Su licencia gratuita es exclusivamente para uso interno: Atlas no redistribuye estos datos. El
endpoint oficial entrega OHLCV bruto, cierre ajustado, dividendos y splits en una misma respuesta.

Tiingo requiere `TIINGO_API_KEY`. Atlas la envía exclusivamente en la cabecera `Authorization`;
nunca aparece en URL, caché, metadatos, artefactos, registros ni Git. En Windows,
`scripts/set-tiingo-key.ps1` la cifra con DPAPI dentro del runtime y solo el mismo usuario puede
descifrarla. La caché fresca dura veinte horas.

Alpha Vantage se conserva como adaptador alternativo. `TIME_SERIES_DAILY` entrega datos brutos y
`TIME_SERIES_DAILY_ADJUSTED` se usa únicamente si el plan asociado a `ALPHA_VANTAGE_API_KEY` lo
permite. Elegirlo requiere `--provider alpha-vantage`; no existe cambio silencioso de proveedor.

Referencias oficiales revisadas el 21 de agosto de 2026:

- Tiingo EOD: <https://www.tiingo.com/documentation/end-of-day>
- autenticación Tiingo: <https://www.tiingo.com/documentation/general/connecting>
- precios y límites Tiingo: <https://www.tiingo.com/about/pricing>

## Semántica

- Tiingo conserva OHLCV bruto y añade `adjusted_close`, `dividend_amount` y
  `split_coefficient`; la base se rotula
  `price_basis=raw_ohlcv_with_adjusted_close_and_actions`.
- La ruta básica de Alpha Vantage usa `price_basis=raw`; sus campos de ajuste permanecen nulos.
- `--adjusted` solo modifica Alpha Vantage. Tiingo EOD ya incorpora ajustes y acciones.
- Atlas no calcula rendimiento total con series brutas ni mezcla bases silenciosamente.
- `availability_policy=next_bar` obliga a rezagar cualquier señal basada en el cierre.
- La moneda inicial es USD y el universo piloto son emisores estadounidenses.

## Procedencia y almacenamiento

Cada respuesta original se conserva bajo `.atlas-runtime/raw/market/<provider>`. Cada snapshot
registra SHA-256, URL pública sin credencial, hora de observación y estado de caché. Las barras
heredan esa procedencia y se escriben en `market_prices_eod`; revisiones posteriores se conservan
por hash.

Si coexisten datos brutos y ajustados para una fecha, la lectura analítica prefiere la observación
con acciones corporativas completas. La vista `market_prices_eod_latest` conserva la observación
más reciente por base. Los artefactos incluyen CSV, resumen y manifiesto.

## Calidad

El flujo falla si encuentra columnas faltantes, nulos, claves duplicadas, precios no positivos,
volumen negativo, OHLC incoherente, fechas futuras, empresa cruzada o linaje roto. Barras de fin de
semana, datos con más de siete días o retornos diarios absolutos mayores al 80 % generan alertas
para revisar calendario, acciones corporativas o errores del proveedor.

Una serie ajustada también falla si `adjusted_close` o el coeficiente de split no son positivos, si
el dividendo es negativo o si cualquiera de los tres campos está ausente. `research_grade` exige
al menos 2.000 observaciones, 3.650 días de extensión y cobertura explícita de acciones
corporativas; unas pocas barras brutas nunca superan esa puerta.

## Limitaciones

- El plan gratuito de Tiingo es para uso individual e interno; no habilita redistribución ni una
  aplicación pública de datos.
- El histórico no reconstruye cuándo el proveedor publicó una corrección; los backtests usan la
  regla conservadora de la barra siguiente.
- Datos intradía, tiempo real, opciones y trading quedan fuera de alcance.
- Antes de ampliar el universo, uso comercial o distribución se revisarán licencia, límites y
  cobertura nuevamente.
