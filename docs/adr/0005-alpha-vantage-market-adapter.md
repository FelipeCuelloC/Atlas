# ADR 0005 · Adaptador de mercado desacoplado con Alpha Vantage como piloto

- Estado: sustituido como predeterminado por ADR 0006; adaptador alternativo conservado
- Fecha: 2026-08-21

## Contexto

Atlas necesita precios reales antes de calcular valoración, vigilar tesis o evaluar estrategias. Los
datos de mercado tienen condiciones de uso, límites y semánticas de ajuste diferentes; el núcleo no
debe quedar acoplado a un proveedor ni asumir que una descarga gratuita permite redistribución.

## Decisión

Implementar un adaptador pequeño sobre el endpoint diario oficial de Alpha Vantage, con transporte
inyectable, caché verificada y URL almacenada sin credencial. La primera serie es bruta y se etiqueta
como tal. DuckDB conserva un esquema capaz de recibir más adelante cierres ajustados, dividendos y
splits sin reinterpretar la historia existente.

## Consecuencias

- Una clave es necesaria para símbolos distintos a ejemplos públicos del proveedor.
- El límite gratuito sirve para el piloto, no para un universo amplio.
- Los resultados iniciales no representan retorno total.
- Cambiar de proveedor no altera los contratos de calidad, almacenamiento o investigación.
