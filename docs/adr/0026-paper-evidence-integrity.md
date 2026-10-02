# ADR 0026 · Integridad temporal y diagnóstico de evidencia paper

Fecha: 2026-10-02. Estado: aceptado para v0.22.

## Contexto

Las corridas locales posteriores al corte documentado contenían valuaciones recapturadas,
una sesión del día de entrada y artefactos operativos antiguos. El precio global más reciente
no demostraba cobertura de todas las posiciones. Una fecha sin ingesta no aparecía en continuidad.

## Decisión

El diagnóstico consulta DuckDB en modo read-only y verifica las cadenas nativas sin crear runtime.
Los precios disponibles se filtran por `observed_at <= now`; una revisión posterior no cambia
el diagnóstico de un instante pasado. Los artefactos actuales deben corresponder al corte, puntas
reales, snapshots observados y dependencias verificadas. Promoción vuelve a contrastarlos con
el estado real, incluidos controles e identidad; evidencia obsoleta falla cerrada.

La elegibilidad se proyecta sin modificar ledgers: exige fecha posterior a entrada. Toda conversión
ejecutada hoy registra su hora real; fechas históricas se rotulan backfill y no aportan madurez.
Una recaptura conserva la primera fila y su elegibilidad, declara procedencia y compara posiciones,
precios, valores y efectivo. Cambios económicos requieren revisión; no se reparan automáticamente.

Continuidad exige únicamente sesiones cuyo cierre ya ocurrió, independientemente de la ingesta.
El calendario explícito cubre solo NYSE cash equities 2026, con festivos y cierres anticipados.
Fuente: [NYSE Hours & Calendars](https://www.nyse.com/trade/hours-calendars), consultada el
2 de octubre de 2026. Años no cubiertos producen error accionable; ampliar cobertura requiere
versionar el calendario y verificar la fuente, sin red durante el cálculo central.

Los ledgers shadow y paper se añaden físicamente con lock exclusivo, comprobación de punta,
flush/fsync y verificación posterior. Un último JSON sin LF recibe el separador al añadir;
los bytes previos nunca se reemplazan. Un lock abandonado o escritura interrumpida exige revisión.

## Consecuencias y límites

Los huecos históricos permanecen visibles. Nuevos artefactos sellados pueden coexistir con una
compuerta bloqueada. Idempotencia significa que repetir el mismo corte no duplica evidencia;
cada diagnóstico operativo genera su propio artefacto con hora real.

No cambia la separación de identidades ni la autoridad humana de ADR 0024/0025.
`recommendation: null`, `investment_ready: false`, `live_trading: false`, órdenes cero y máximo
`review_ready_execution_disabled`. No se introduce proveedor, dependencia ni componente externo.
