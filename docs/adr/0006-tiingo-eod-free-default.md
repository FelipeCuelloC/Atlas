# ADR 0006 · Tiingo EOD como proveedor gratuito predeterminado

- Estado: aceptado
- Fecha: 2026-08-21

## Contexto

La puerta de calidad de Atlas exige diez años de precios, cierre ajustado, dividendos y splits. El
endpoint ajustado seleccionado inicialmente en Alpha Vantage requiere un plan pago y no es adecuado
para la etapa local del proyecto. Reducir la puerta de calidad o presentar precios brutos como
ajustados dañaría la validez de cualquier análisis posterior.

## Decisión

Usar el endpoint EOD oficial de Tiingo como fuente predeterminada. El plan Starter individual es
gratuito, permite uso interno, cubre 30+ años y sus límites superan las necesidades del piloto. La
respuesta incluye precios crudos y ajustados, dividendos y factores de split.

La autenticación se envía por cabecera. Atlas conserva el snapshot original y una URL pública sin
token, valida el hash al reutilizar caché y normaliza la respuesta al contrato neutral de mercado.
Alpha Vantage permanece disponible mediante selección explícita.

## Consecuencias

- El usuario debe crear una cuenta gratuita y proporcionar su token una sola vez.
- Los datos gratuitos no se redistribuyen y el uso comercial requiere una nueva revisión.
- El núcleo, DuckDB, la calidad y la investigación no dependen de Tiingo ni de Alpha Vantage.
- Un cambio futuro de proveedor requiere un ADR, pruebas deterministas y caché offline verificable.
