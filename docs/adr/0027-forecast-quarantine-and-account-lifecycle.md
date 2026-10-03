# ADR 0027 · Cuarentena de pronósticos y ciclo de vida de cuentas paper

Fecha: 2026-10-03. Estado: aceptado para el cierre de v0.22.

## Contexto

La instalación real dejó de producir evidencia el 1 de septiembre de 2026 por cuatro causas
encadenadas, todas verificadas sobre los ledgers:

1. La estrategia admitía 45 % por posición (`quant_baseline.json`) y la cartera sombra y el plano
   de control rechazan más de 40 %. El ledger forward no comprobaba ningún máximo, así que selló
   15 pronósticos con COST en 40,91 %. La cartera sombra valida todo el ledger en cada corrida y
   un solo registro inválido detenía el ciclo completo.
2. El ledger sellaba un pronóstico nuevo cada vez que cambiaba el hash del dataset, aunque la
   decisión y la cartera fueran las mismas: 5 para la decisión del 31 de julio y 15 para la del
   31 de agosto. Los pesos derivaban en el decimotercer decimal entre snapshots.
3. Las cuentas paper no se cerraban nunca y el plano de control limita a 5 cuentas activas.
4. Las cuentas abiertas acumularon huecos irrecuperables mientras el ciclo estuvo detenido; la
   política de continuidad exige cero faltantes sobre todas las cuentas.

## Decisión

**Cuarentena.** `state/forward_quarantine.jsonl` es un ledger encadenado y append-only. Solo el
owner ligado al sistema operativo puede añadirle registros, con frase exacta de confirmación y
motivo. Solo admite pronósticos que fallan la política sombra de forma determinista y que no
tienen cuenta paper. Un pronóstico en cuarentena sigue sellado y visible, no abre cuenta y no
cuenta para madurez. El ledger forward no se reescribe y ningún límite cambia. Un registro de
cuarentena que no coincide con el hash del pronóstico sellado hace fallar el ciclo.

**Un pronóstico por decisión.** La huella de evidencia usada para suprimir duplicados excluye el
hash del dataset y los pesos: estrategia, fecha de decisión, horizontes y costo identifican la
apuesta. Un snapshot refrescado de la misma decisión no es evidencia independiente.

**Límites alineados.** `portfolio.max_weight` baja de 0,45 a 0,40; es una nueva versión de la
configuración de la estrategia y cambia su huella. `quant_forward_validation.json` declara
`maximum_position_weight` y el ledger rechaza sellar por encima. `limit_coherence.py` verifica
`estrategia ≤ forward ≤ sombra ≤ control` y lo publica como bloqueo en el diagnóstico.

**Ciclo de vida.** Un evento sombra `account_closed` cierra la cuenta con uno de tres motivos:

- `matured`: reunió las sesiones elegibles de `account_lifecycle.json` (63) sin huecos hasta su
  última sesión. Sigue contando para la compuerta de promoción.
- `expired_incomplete`: transcurrieron 126 sesiones sin madurar. No cuenta.
- `retired_by_owner`: retiro firmado por el owner con motivo. No cuenta.

Una cuenta cerrada deja de valuarse, sale del conteo de cuentas activas y solo debe sesiones
hasta su fecha de cierre. Las cuentas que no maduraron conservan sus huecos visibles en el
reporte de continuidad (`excluded_missing_sessions`) y salen de la compuerta. El reconciliador
independiente reimplementa la regla de cierre.

**Calendario.** Se añade NYSE 2027 con festivos observados y el cierre anticipado del 26 de
noviembre. Fuente: [NYSE Hours & Calendars](https://www.nyse.com/trade/hours-calendars).

## Alternativas descartadas

- Subir el límite sombra a 45 %: relaja un control de riesgo para acomodar un error de datos.
- Editar o borrar los 15 registros: rompe la cadena y destruye evidencia.
- Omitir automáticamente pronósticos inválidos: oculta un fallo que debe decidir una persona.
- Subir el tope a 8 cuentas con cierre a 126 sesiones: relaja un límite sin necesidad.

## Consecuencias y límites

La evidencia prospectiva de la Fase 4 empieza de nuevo con el primer pronóstico posterior al
arreglo; los 20 pronósticos anteriores no aportan madurez. Retirar una cuenta no borra sus
huecos: los saca de la compuerta y los deja contados. El retiro no puede usarse para aparentar
madurez, porque una cuenta retirada nunca cuenta.

Con una decisión por mes y cierre a 63 sesiones elegibles conviven tres o cuatro cuentas, por
debajo del tope de cinco. La política de cero faltantes no cambia: una sesión sin capturar a
tiempo impide madurar a esa cuenta hasta que venza o sea retirada.

`recommendation: null`, `investment_ready: false`, `live_trading: false`, órdenes cero y máximo
`review_ready_execution_disabled`. No se introduce proveedor, dependencia ni componente externo.
