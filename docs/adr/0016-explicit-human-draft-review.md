# ADR 0016 · Evaluación humana explícita de borradores

## Estado

Aceptado para Atlas v0.13.

## Contexto

Un worker local puede producir JSON válido y citas existentes sin que el resultado sea relevante o
correcto. Contar borradores creados mediría actividad, no utilidad, y permitir que el modelo evalúe
su propia salida ocultaría ese problema.

## Decisión

Crear un ledger separado de feedback humano. Cada revisión apunta a un borrador sellado, exige
confirmación explícita y registra controles discretos junto con tiempo ahorrado declarado. El
resultado es inmutable e idempotente. La API solo proyecta el ledger; la escritura permanece en un
comando local consciente y no autenticamos usuarios mediante el navegador.

No usamos el término “aceptado”: `useful` mide utilidad como punto de partida, pero conserva el
borrador original sin aceptar y la tarea sin completar. Ninguna métrica produce una afirmación de
calidad, recomendación o selección automática.

## Consecuencias

Atlas puede aprender con evidencia qué tareas conviene delegar y qué prompts fallan. La etiqueta de
revisor identifica una sesión local, no demuestra identidad criptográfica. Las métricas de minutos
son autorreportadas y deben interpretarse como operativas, no como causalidad.

## Criterio para ampliar

Comparar modelos o prompts requerirá asignación prospectiva, una rúbrica estable, tamaño de muestra
definido y control de dificultad por tarea. Una interfaz mutable requerirá autenticación local y un
contrato separado de autorización.
