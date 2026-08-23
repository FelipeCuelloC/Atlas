# Etapa 20 · Fundaciones de operación controlada

## Resultado

Atlas v0.20 puede ejecutar un ciclo paper completo, causal y auditable con un solo comando:

```powershell
.\scripts\run-phase4.ps1
```

El ciclo actualiza la cartera sombra, registra como sesiones elegibles únicamente observaciones
posteriores al pronóstico y capturadas a tiempo, reconstruye las cuentas con un reconciliador
independiente, aplica límites duros y evalúa una compuerta de promoción. No contiene adaptadores de
bróker ni una ruta que pueda enviar órdenes.

## Capas

1. `paper_sessions.py` convierte valuaciones reales del ledger sombra en evidencia append-only. Una
   ejecución tardía queda registrada, pero no aumenta la madurez.
2. `paper_reconciliation.py` repite efectivo, fills, posiciones, NAV y retorno sin llamar al
   reconciliador del simulador. También verifica el manifiesto publicado.
3. `control_plane.py` aplica notional, concentración, número de posiciones, apalancamiento,
   cortos, frescura, pérdida diaria y drawdown. El kill switch puede activarse desde varios roles;
   solo `risk_officer` puede liberarlo con una frase explícita.
4. `promotion_gate.py` exige evidencia sostenida y aprobaciones distintas de owner y risk officer.
   Incluso con todos los requisitos cumplidos produce `review_ready_execution_disabled`: nunca
   habilita ejecución automáticamente.
5. `phase4_pipeline.py` sella los cuatro resultados y sus identificadores en un manifiesto común.

## Umbral de madurez

El contrato real exige, como mínimo:

- 63 sesiones prospectivas elegibles por pronóstico;
- 3 pronósticos maduros;
- 3 evaluaciones forward completas de al menos 21 sesiones;
- 84 días calendario de observación;
- cero discrepancias de reconciliación y cero límites duros violados;
- aprobaciones vigentes de dos personas/roles distintos.

Estos números son condiciones mínimas de revisión, no una prueba de rentabilidad ni una
recomendación.

## Estado real del 23 de agosto de 2026

El ciclo final de validación es `phase4-20260823T072723328531Z-efc38759`. Encontró un pronóstico
prospectivo y una cuenta esperando la primera sesión posterior, pero cero sesiones elegibles. La
reconciliación independiente pasó, los controles duros pasaron y no existieron órdenes. La
compuerta permanece en `collecting_evidence`, que es el único resultado temporalmente correcto.

## Operación diaria

El script `scripts/install-phase4-task.ps1` permite registrar una tarea diaria de Windows, pero no
se instala automáticamente. Debe ejecutarse después del ciclo Research Operations que actualiza el
ledger prospectivo; los horarios predeterminados son 20:30 y 21:00 respectivamente. La programación
solo recopila evidencia paper: no aprueba un piloto, no usa credenciales y no crea conectividad con
un bróker.

## Limitaciones abiertas

- La identidad respaldada por el sistema operativo, pendiente en v0.20, fue incorporada en
  [v0.21](STAGE_21.md); todavía requiere inscripción consciente de dos personas distintas.
- La madurez requiere el paso de sesiones futuras reales y no puede acelerarse con backfill.
- Un piloto real será otra tarea explícita, con revisión humana al momento de actuar y un alcance
  nuevo de seguridad. v0.20 no lo implementa ni lo autoriza.
