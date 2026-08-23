# Etapa 8 · Research Operations

## Objetivo

Atlas v0.8 convierte las piezas de investigación ya existentes en un ciclo operativo local,
idempotente y observable. El ciclo inspecciona el runtime, decide si es seguro ejecutar el
laboratorio cuantitativo, conserva alertas y salud, y actualiza el ledger prospectivo mediante la
misma tubería auditada de v0.7.

Esta etapa automatiza investigación, no inversión. `investment_ready` y `live_trading` permanecen
en `false`; `recommendation` y `automatic_execution` permanecen en `null`.

## Secuencia del ciclo

1. Adquiere un lock exclusivo para impedir dos corridas simultáneas.
2. Valida el contrato versionado `config/research_operations.json`.
3. Inspecciona DuckDB, cobertura y frescura de mercado, espacio libre y cadena prospectiva.
4. Calcula una huella determinista de fecha, configuraciones y datos de mercado.
5. Devuelve la corrida existente si esa huella ya fue procesada correctamente.
6. Si existe una condición crítica, registra un ciclo `blocked` y no ejecuta Quant Lab.
7. Si el preflight lo permite, ejecuta la tubería cuantitativa completa y vuelve a medir salud.
8. Escribe artefactos, añade un registro encadenado y actualiza el heartbeat atómicamente.

## Umbrales iniciales

El contrato predeterminado exige al menos cinco símbolos. Genera una advertencia después de cinco
días calendario sin datos y bloquea después de diez. También bloquea con menos de 2 GB libres.
Son umbrales operativos, no una opinión sobre mercado, y quedan versionados para que un cambio sea
visible en Git.

## Idempotencia e integridad

`state/research_operations.jsonl` es append-only y enlaza cada registro con SHA-256. La clave de
corrida liga el corte, los contratos y la huella de las observaciones de mercado. Repetir el mismo
estado devuelve el artefacto anterior y no ejecuta un segundo experimento.

El lock activo falla de forma cerrada. Si su marca supera el límite configurado, Atlas lo mueve a
`state/stale_locks/` antes de continuar; no lo elimina silenciosamente. Tanto el ledger operativo
como el prospectivo son *rewrite-evident*, no tamper-proof: un atacante con control total del disco
podría reescribir archivos y código.

## Artefactos

Cada ciclo vive en `.atlas-runtime/artifacts/operations/<run-id>/` y contiene:

- `summary.json`: estado, pasos, alertas y corrida cuantitativa asociada.
- `preflight_health.json` y `health.json`: salud antes y después.
- `alerts.json`: mensajes accionables con severidad y condición bloqueante.
- `audit.json`: comprobación explícita de las barreras research-only.
- `config.json` y `manifest.json`: contrato aplicado y hashes de artefactos.

El heartbeat vive en `.atlas-runtime/state/research_operations_heartbeat.json`. Todo el runtime
permanece fuera de Git.

## Ejecución

Sobre datos ya almacenados:

```powershell
.\scripts\run-stage8-research-ops.ps1
```

Para ejecutar antes la actualización empresarial diaria con las credenciales locales ya
configuradas:

```powershell
.\scripts\run-stage8-research-ops.ps1 -RefreshResearch
```

La tarea de Windows no se instala automáticamente. Después de revisar horario, proveedor y
credenciales puede instalarse con:

```powershell
.\scripts\install-stage8-task.ps1 -At '20:30' -RefreshResearch
```

Sin `-RefreshResearch`, la tarea comprueba y procesa únicamente datos almacenados. Una corrida
`blocked` devuelve código 2 para que el Programador de tareas pueda señalar el fallo.

## Fuera de alcance

- Órdenes, bróker, paper trading o promoción automática.
- Notificaciones por correo, chat o servicios premium.
- Reparación automática de datos o de ledgers alterados.
- Supresión de alertas críticas para mantener una tarea “verde”.
- Afirmar que una evaluación prospectiva pendiente ya valida una estrategia.

## Definición de terminado

- Pruebas sin red demuestran idempotencia, exclusión mutua y recuperación auditable de locks.
- Datos viejos o insuficientes y una cadena alterada bloquean Quant Lab.
- API y frontend distinguen claramente datos reales de fallback demostrativo.
- Una corrida real escribe salud, alertas, auditoría, manifiesto, ledger y heartbeat.
- Una segunda corrida con el mismo estado no duplica el experimento ni el registro operativo.
