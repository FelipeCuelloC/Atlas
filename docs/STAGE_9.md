# Etapa 9 · Shadow Portfolio

## Objetivo

Atlas v0.9 transforma cada pronóstico sellado del ledger prospectivo en una cuenta nocional que
puede seguirse en el tiempo sin conectarse a un bróker. La cuenta reproduce una entrada long-only,
aplica fricción explícita y valora posiciones únicamente con observaciones almacenadas.

Es una contabilidad de investigación, no una cuenta de inversión. No usa credenciales, no crea
órdenes y mantiene `recommendation: null`, `investment_ready: false` y `live_trading: false`.

## Contrato temporal

1. La fuente es exclusivamente un pronóstico ya sellado en
   `state/quant_forward_validation.jsonl`.
2. La cuenta se abre con un notional ficticio, sin alterar el pronóstico.
3. La entrada usa la primera sesión común de todos los símbolos **estrictamente posterior** a
   `issued_as_of`; nunca el cierre conocido al emitir la señal.
4. El precio simulado de compra incluye slippage y la caja descuenta comisiones.
5. La valoración usa la última sesión común disponible al corte solicitado.
6. Una revisión distinta de la fuente para un corte ya registrado se rechaza en vez de reescribir
   el pasado.

Si todavía no existe una sesión posterior, la cuenta permanece `awaiting_entry`. Ese estado es un
resultado válido y evita inventar un fill con información imposible.

## Límites iniciales

`config/shadow_portfolio.json` define USD 100.000 nocionales por pronóstico, 5 bps de comisión,
2 bps de slippage, mínimo tres posiciones, peso máximo de 40%, sin cortos y sin apalancamiento. El
límite de 40% admite el pronóstico piloto vigente, cuya posición mayor es 39,51%, pero sigue siendo
una barrera explícita y versionada.

## Ledger y conciliación

`state/shadow_portfolio.jsonl` conserva eventos `account_opened`, `entry_simulated` y `valuation`.
Cada evento tiene secuencia, identificador determinista, hash propio y hash del evento anterior.
Antes y después de añadir eventos Atlas verifica la cadena completa.

La conciliación reconstruye independientemente unidades, caja, comisiones, marcas, NAV y retorno.
Un fill duplicado, un NAV forjado, una secuencia rota o un evento desconocido detienen el ciclo.
La cadena es *rewrite-evident*, no una firma externa ni almacenamiento inmutable.

## Artefactos

Cada actualización vive en `.atlas-runtime/artifacts/shadow/<run-id>/`:

- `summary.json`: estado, cuentas, fricciones y barreras de seguridad.
- `accounts.json`: estado conciliado de cada cuenta nocional.
- `events_appended.json`: solo los eventos añadidos en esa actualización.
- `audit.json`: comprobación de ledger, broker, credenciales y órdenes.
- `config.json` y `manifest.json`: contrato aplicado y hashes de archivos.

Research Operations incluye el resumen en su propio artefacto. La API expone únicamente lecturas
mediante `GET /api/shadow/runs` y `GET /api/shadow/latest`.

## Ejecución

El ciclo integrado recomendado es:

```powershell
.\scripts\run-stage9-shadow-portfolio.ps1
```

También puede ejecutarse la conciliación aislada para diagnóstico:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance shadow-portfolio --as-of 2026-08-22
```

La tarea de Windows no se instala sola. Tras revisar el horario:

```powershell
.\scripts\install-stage9-task.ps1 -At '20:45'
```

## Fuera de alcance

- Broker sandbox o real, credenciales y envío de órdenes.
- Capital real, margen, cortos, leverage o rebalanceos intradía.
- Fills de alta fidelidad, bid/ask, impacto, colas o liquidez intradía.
- Declarar que una cuenta pendiente o con poco historial valida la estrategia.
- Promoción, recomendación o dimensionamiento automático de capital.

## Definición de terminado

- Una señal sellada abre una sola cuenta nocional e idempotente.
- Ninguna entrada usa la sesión de emisión ni una sesión anterior.
- Comisión, slippage, caja, unidades, NAV y retorno se reconcilian por replay.
- Alteraciones del ledger o revisiones del mismo corte fallan de forma cerrada.
- Research Operations, API y frontend muestran el estado sin habilitar acciones.
- Pruebas, Ruff, TypeScript, build y navegador pasan, y una repetición real no duplica eventos.
