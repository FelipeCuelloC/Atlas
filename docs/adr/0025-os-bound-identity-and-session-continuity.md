# ADR 0025 · Identidad ligada al SO y continuidad prospectiva

## Estado

Adoptada en Atlas v0.21.

## Decisión

Los roles `owner` y `risk_officer` se vinculan a subjects distintos proporcionados por el sistema
operativo mediante un flujo de solicitud y patrocinio. Solo se persiste un fingerprint SHA-256. La
liberación del kill switch y las aprobaciones de piloto verifican nuevamente esa identidad.

Cada ciclo paper publica además un artefacto independiente de continuidad. Compara las fechas
comunes de precios posteriores a la entrada simulada con sesiones paper elegibles y bloquea ante
faltantes, capturas tardías, cobertura parcial o cadenas alteradas.

La emisión forward deduplica evidencia idéntica entre días: solo un cambio en la cartera, decisión,
dataset o política puede crear otro pronóstico.

## Motivos

Una etiqueta libre no demuestra separación de funciones. Del mismo modo, contar únicamente los
registros existentes no revela una jornada que el proceso omitió. Ambos huecos permitirían que una
compuerta pareciera madura sin evidencia suficiente.

## Consecuencias

- Se necesitan dos cuentas locales distintas para completar los roles sensibles.
- La inscripción no se automatiza y no se almacena el identificador original del sistema.
- La continuidad empieza después de la entrada, para no confundir el fill con una valuación.
- El backfill documenta una omisión, pero no la vuelve prospectivamente elegible.
- Operación y promoción fallan cerradas ante cualquier discontinuidad.
- La decisión no introduce bróker, credenciales de trading ni envío de órdenes.
