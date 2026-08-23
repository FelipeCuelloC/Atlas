# ADR 0019 · Ciclo de vida histórico verificable

## Estado

Aceptado para Atlas v0.16.

## Contexto

El universo temporal v0.5 podía expresar intervalos, pero la única corrida real retroproyectaba la
watchlist actual. Descargar un listado vigente o interpretar el fin de una serie como deslistado
habría producido una afirmación falsa. Los tickers además pueden reciclarse y la búsqueda de texto
puede devolver emisores de otros países con el mismo símbolo.

## Decisión

Formar una cohorte hash determinista desde el directorio oficial de Tiingo y fijar el hash, la
fecha, la semilla y los símbolos. Excluir identidades ambiguas y todo ticker con múltiples ciclos.
Verificar cada ciclo con el endpoint exacto de metadatos EOD, conservar la respuesta y exigir una
brecha mínima de treinta días para clasificar cobertura terminada. Derivar cada retorno terminal
desde snapshots EOD inmutables y obligar al backtest a liquidar después del último retorno.

Atlas denomina el resultado una cohorte histórica de valores cubiertos, no membresía de índice ni
censo del mercado. Una fila sin precio terminal completo impide declarar control de supervivencia.

## Consecuencias

Las estrategias pueden atravesar desapariciones reales sin mantener silenciosamente al ganador
actual. El conjunto sigue sujeto a cobertura del proveedor y a revisiones anteriores a Atlas. Los
hashes hacen reproducible el snapshot usado, pero no crean vintages que nunca se observaron.

## Criterio para ampliar

Una fuente de acciones corporativas o membresía de índice podrá reemplazar o complementar esta
cohorte únicamente si conserva identidad permanente, fechas efectivas, historial de correcciones,
licencia compatible y pruebas contra tickers reciclados.
