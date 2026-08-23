# Etapa 13 · Human Draft Review Bench

## Objetivo

Atlas v0.13 mide si los borradores locales realmente ahorran trabajo. Una persona evalúa cada
borrador en cuatro dimensiones explícitas: veredicto, citas, relevancia, exactitud factual y minutos
ahorrados. Atlas agrega resultados descriptivos, pero no se califica a sí mismo ni convierte una
revisión en una decisión de inversión.

## Contrato humano

El comando exige `-ConfirmHumanReview` y una etiqueta local de revisor. Los veredictos son:

- `useful`: exige que citas, relevancia y hechos hayan pasado;
- `needs_revision`: el borrador puede servir como punto de partida, pero requiere corrección;
- `rejected`: exige al menos un control fallido.

`not_checked` es válido para una revisión incompleta, pero nunca para declarar un borrador útil. La
revisión o el rechazo también exigen una nota explicativa para que el feedback sea accionable. La
primera revisión de cada borrador es inmutable; una repetición exacta es idempotente y una revisión
distinta se rechaza para no reescribir el juicio original.

## Uso

Los identificadores están en el último `drafts.json`. Después de contrastar el texto con sus
fragmentos citados:

```powershell
.\scripts\run-draft-review.ps1 `
  -DraftRun drafts-20260823T002942472261Z-083b113e `
  -TaskId task-194e5161443887ba0977 `
  -Verdict needs_revision `
  -CitationCheck pass `
  -RelevanceCheck fail `
  -FactualCheck not_checked `
  -MinutesSaved 4 `
  -Reviewer felipe `
  -Note 'Las citas existen, pero la selección temática debe mejorar.' `
  -ConfirmHumanReview
```

El ejemplo ilustra la sintaxis; no registra por sí mismo una evaluación real.

## Artefactos y métricas

Cada revisión vive en `.atlas-runtime/artifacts/draft-reviews/<review-id>/` y contiene `review.json`,
`metrics.json`, `summary.json`, `audit.json` y `manifest.json`. El ledger
`state/draft_reviews.jsonl` conserva identidad, fuente, hashes, revisor, controles y resultado en
una cadena append-only.

Las métricas agregadas incluyen conteos por veredicto, tasas de aprobación por control y minutos
ahorrados. Antes de diez revisiones, `sample_status` permanece `insufficient_sample`; incluso
después, `quality_claim` continúa nulo hasta que un contrato posterior defina una comparación válida.

## Invariantes

- El manifiesto del lote original debe seguir verificando antes de aceptar una revisión.
- La fecha de revisión no puede preceder la generación del borrador.
- Registrar utilidad no cambia `accepted: false` del borrador ni completa su tarea.
- La revisión no invoca modelos, internet, código, credenciales, broker u órdenes.
- API y frontend son únicamente de lectura; no contienen botones que finjan identidad humana.

## Fuera de alcance

- Corregir o reemplazar una revisión humana ya sellada.
- Elegir automáticamente un modelo o prompt ganador.
- Entrenar o afinar modelos con feedback todavía insuficiente.
- Aceptar tesis, emitir recomendaciones o habilitar ejecución.

## Definición de terminado

- Validación estricta de fuente y entrada humana.
- Ledger encadenado, revisión inmutable y replay idempotente.
- Métricas descriptivas con umbral de muestra y afirmación de calidad nula.
- API de solo lectura y estado vacío real cuando no existen revisiones.
- Vista responsive que separa borrador generativo de evaluación humana.
- Tests, Ruff, TypeScript, build y navegador pasan sin registrar feedback ficticio.
