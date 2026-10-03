# Etapa 22 · Integridad y diagnóstico de operación paper

## Alcance aprobado

Atlas v0.22 endurece los flujos existentes de Fase 4. Conserva los ledgers originales,
excluye el día de entrada de madurez, hace explícitas las recapturas y detecta datos
ausentes mediante un calendario estadounidense versionado. Un diagnóstico consulta
DuckDB en modo read-only y nunca crea evidencia.

## Definición de terminado

1. Diagnóstico CLI de solo lectura con mercado, cadenas, continuidad y bloqueos.
2. Elegibilidad estrictamente posterior a entrada, sin reescribir registros históricos.
3. Recapturas deterministas: conservar la primera captura, auditar procedencia y rechazar
   discrepancias económicas; nunca mejorar retrospectivamente elegibilidad.
4. Frescura y retornos disponibles por posición, aun con mercado global fresco.
5. Faltantes, tardías, cobertura parcial y ausencia total contrastados con calendario versionado.
6. Evidencia operativa ligada a hashes y puntas actuales, con bloqueo de artefactos antiguos.
7. Diagnóstico y acciones visibles en CLI, API local de lectura y Operaciones.
8. Pruebas offline, Ruff, TypeScript, build y navegador; documentación y ADR actualizados.
9. Dos ciclos reales auditables sin duplicar evidencia, con huecos históricos visibles.

## Límites

`recommendation: null`, `investment_ready: false`, `live_trading: false`, órdenes cero.
Máximo `review_ready_execution_disabled`. No bróker, custodia, inscripción de roles ni
aprobaciones humanas automáticas. Ningún backfill sustituye evidencia prospectiva.

## Plan de implementación

Se implementa en la rama `codex/stage22-integrity`, sin modificar el checkout principal.

- [x] Sesiones: pruebas de recaptura/día de entrada/cambio económico; corregir proyección
  de elegibilidad y conversión conservando los bytes históricos. Validar `tests/test_paper_sessions.py`.
- [x] Calendario y continuidad: pruebas de día sin ninguna ingesta, festivos, corte anterior
  al cierre y calendario fuera de cobertura. Compartir cálculo puro entre diagnóstico y ciclo.
- [x] Diagnóstico y controles: `inspect_phase4(runtime_root, as_of, now)` devuelve cadenas,
  cobertura, artefactos vigentes y acciones; DuckDB read-only. Pruebas de corrupción,
  snapshot antiguo, hash inválido y runtime inexistente sin escrituras.
- [x] CLI/API/Operaciones: comando `phase4-status`, endpoint `/api/phase4/status` y panel
  de diagnóstico real separado del demo. Validar contrato API, TypeScript, build y navegador.
- [x] Integración y cierre: suite completa, revisión de cambios, versión y documentación;
  dos ciclos auditados sobre instalación, verificar idempotencia de ledgers y publicar resultados locales.

## Decisiones de ejecución

La aprobación del plan en conversación autoriza implementar sin otra aprobación intermedia.
Se conserva cada entrada histórica; exclusiones se publican como proyección verificable.
Las capturas históricas nunca se vuelven elegibles por ejecutar hoy el convertidor.
La segunda cuenta de Windows y las aprobaciones de promoción siguen siendo tareas humanas.

## Verificación y bloqueo de cierre · 2 de octubre de 2026

Los criterios 1–8 están implementados. El criterio 9 permanece bloqueado en la instalación real:
dos intentos auditados a las 20:45:11 y 20:45:15 UTC fallaron antes de escribir evidencia porque
15 pronósticos sellados superan el límite del 40% por posición de la configuración shadow.
El error es `forward holding violates the shadow weight limit`. No se alteraron pronósticos,
límites, identidades ni compuerta. No existe un nuevo ciclo completo ni nuevos manifiestos reales.

SHA-256 y longitud de DuckDB y seis ledgers se conservaron entre ambos intentos.
La idempotencia de estos rechazos está verificada; no equivale a demostrar dos ciclos completos
exitosos sobre esta instalación. Las pruebas offline sí verifican repetición de un ciclo completo
con insumos válidos. La resolución del conflicto entre pronósticos sellados y política requiere
una decisión humana específica; al 2 de octubre v0.22 no incluía cuarentena ni omisión automática.

El diagnóstico final mantiene 20 pronósticos, 21 eventos shadow, un registro paper de entrada
excluido, cero sesiones efectivas y cero pronósticos maduros. Exige 101 sesiones esperadas
sumadas entre pronósticos (28 fechas distintas), todas ausentes; la cobertura parcial y ausencia de ingesta
permanecen visibles. Las cuatro familias de artefactos de agosto verifican sus hashes pero están
obsoletas para el corte actual. La identidad independiente de riesgo sigue pendiente.

Se incorporaron regresiones de promoción obsoleta, ingesta antes de cierre, precios observados
en el futuro, recaptura con economía diferente, ledger sin LF y madurez que excluye entrada.
La revisión independiente encontró cinco errores, corregidos y cubiertos por pruebas.
La suite completa aprueba 314 pruebas deterministas sin red; Ruff y el formato de los archivos
modificados, TypeScript y build pasan. El calendario no depende de tzdata ni de llamadas de red.
Verificación visual: panel de Operaciones con API de lectura, versión v0.22, bloqueos reales y
sin errores de consola. Los datos y las salidas locales permanecen fuera de Git.

## Desbloqueo · 3 de octubre de 2026

La decisión humana que faltaba quedó tomada y documentada en
[ADR 0027](adr/0027-forecast-quarantine-and-account-lifecycle.md). El análisis de los ledgers
mostró que el límite de 40 % era solo la primera de cuatro causas:

| Causa | Corrección |
|---|---|
| Estrategia a 45 % frente a sombra y control a 40 % | `max_weight` 0,40; tope en el ledger forward; verificación de coherencia |
| Un pronóstico por cada cambio del hash de datos | Un pronóstico por decisión |
| Cuentas que nunca cierran, con tope de 5 activas | Cierre a 63 sesiones elegibles o 126 transcurridas |
| Cuentas activas con huecos irrecuperables | Retiro firmado por el owner; huecos visibles, fuera de la compuerta |

Además se añadió el calendario NYSE 2027, sin el cual todo ciclo fallaría el 1 de enero.

### Comandos nuevos

Ambos exigen la identidad `owner` inscrita y una frase exacta. No reescriben ledgers ni cambian
límites.

```powershell
# Vista previa: no escribe nada.
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime `
  forward-quarantine --actor "<owner>" --reason "<motivo>"

.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime `
  forward-quarantine --actor "<owner>" --reason "<motivo>" `
  --confirmation "QUARANTINE ATLAS FORECASTS"

.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime `
  paper-retire --forecast-id "<id>" --actor "<owner>" --reason "<motivo>" `
  --confirmation "RETIRE ATLAS PAPER ACCOUNTS"
```

### Ensayo sobre una copia de la instalación

Antes de tocar la instalación real se copiaron `state/`, `atlas.duckdb` y el último artefacto
quant a un directorio temporal y se ejecutó allí la secuencia completa:

- Cuarentena: 15 pronósticos (secuencias 6–20). Retiro: 5 cuentas (secuencias 1–5).
- Dos ciclos `phase4-run` consecutivos terminaron con `collecting_evidence`; continuidad,
  reconciliación independiente y límites duros aprobados. El segundo no añadió eventos.
- Los ledgers forward e identidades no cambiaron; sombra y paper conservaron sus bytes previos
  y solo crecieron por el final.
- `phase4-status` dejó cuatro bloqueos, todos legítimos: madurez, evaluaciones forward,
  identidad de riesgo y aprobaciones humanas. Los 101 faltantes históricos siguen contados en
  `excluded_missing_sessions`.

La suite aprueba 331 pruebas deterministas sin red; Ruff, TypeScript y build pasan.

### Cierre sobre la instalación real · 3 de octubre de 2026

El owner ejecutó la cuarentena (15 pronósticos) y el retiro (5 cuentas) con su identidad de
Windows. Después se corrieron dos ciclos consecutivos con corte 2026-10-03:

| Ciclo | Run | Resultado |
|---|---|---|
| 1 | `phase4-20261003T052247073585Z-ac64ea97` | `collecting_evidence`; continuidad, reconciliación y límites aprobados |
| 2 | `phase4-20261003T052256942847Z-37957d6f` | Igual; ningún ledger cambió |

El primer ciclo convirtió seis valuaciones sombra antiguas en registros paper rotulados como
backfill no elegible. El segundo no añadió evidencia. El criterio 9 queda cumplido y la etapa 22
se cierra. Sesiones elegibles: 0; pronósticos maduros: 0; órdenes: 0.

### Pendiente fuera de esta etapa

La ingesta diaria de mercado no completa desde el 29 de septiembre: COST, GOOGL y UNH no tienen
precio del 30 de septiembre y `quant-run` falla cerrado, de modo que todavía no puede sellarse
el pronóstico de esa decisión. La corrida del 1 de octubre se detuvo después de AAPL. La causa
no está diagnosticada.
