# Etapa 11 · Research Work Queue

## Objetivo

Atlas v0.11 convierte huecos ya observados en una cola local, deduplicada y priorizada de trabajo
de investigación. La cola sirve como frontera de delegación: indica qué podría revisar una persona,
qué podría redactar Ollama usando evidencia local y qué debe esperar a que exista una nueva sesión.

Crear una propuesta no equivale a ejecutarla. Cada tarea conserva revisión humana obligatoria y
declara `automatic_execution: false`; el snapshot conserva `tasks_executed: 0`. La cola no abre red,
no modifica código, no usa credenciales y no conoce un adaptador de broker.

## Fuentes permitidas

El recolector solo acepta artefactos locales visibles al corte:

1. alertas del último ciclo de Research Operations;
2. tareas de la última actualización diaria;
3. preguntas abiertas de la investigación más reciente por ticker;
4. cuentas sombra que esperan una sesión futura;
5. ausencia de una primera hipótesis humana medible en el Decision Journal.

El origen queda registrado con ruta relativa y SHA-256. Dos tareas con el mismo tipo, ticker y
título normalizado se consolidan en una identidad estable. Ningún prompt libre o contenido de un
repositorio externo puede crear una clase de trabajo nueva sin cambiar el contrato en código.

## Capacidades y prioridades

- `human_review`: requiere una decisión o verificación humana.
- `local_llm_cited_draft`: Ollama podría preparar después un borrador a partir de evidencia ya
  guardada; v0.11 solo lo identifica.
- `system_wait`: la condición depende de tiempo o datos futuros y no debe forzarse.

Las prioridades `high`, `medium` y `low` ordenan la vista. `maximum_tasks_per_snapshot` limita el
artefacto y `local_llm_batch_limit` documenta un límite futuro, sin activar al modelo local.

## Ledger y artefactos

`state/research_work_queue.jsonl` es append-only, idempotente y encadenado por SHA-256. Una fuente
distinta no puede reemplazar el mismo corte. Cada corrida vive en
`.atlas-runtime/artifacts/work/<run-id>/` y contiene:

- `summary.json`: conteos por prioridad y capacidad, junto con barreras de ejecución;
- `tasks.json`: propuestas normalizadas y trazables;
- `sources.json`: artefactos fuente y hashes;
- `audit.json`: controles de allowlist, límites y ausencia de ejecución;
- `config.json` y `manifest.json`: contrato aplicado e integridad de archivos.

El hash encadenado detecta reescrituras locales, pero no sustituye almacenamiento inmutable ni una
firma externa.

## Ejecución

El ciclo completo recomendado es:

```powershell
.\scripts\run-stage11-work-queue.ps1
```

Para diagnóstico aislado:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance work-queue --as-of 2026-08-22
```

La tarea diaria es opcional y no se instala sola:

```powershell
.\scripts\install-stage11-task.ps1 -At '21:15'
```

## Fuera de alcance

- Ejecutar automáticamente una propuesta o marcarla como terminada.
- Navegar internet, descargar fuentes o escribir código desde la cola.
- Permitir que Ollama invente hechos, evidencia, probabilidades o recomendaciones.
- Reintentar una condición temporal que debe esperar una sesión futura.
- Acceder a credenciales, capital, broker u órdenes.

## Definición de terminado

- Solo fuentes permitidas y visibles al corte generan propuestas.
- Identidades estables deduplican tareas y el límite máximo se aplica de forma determinista.
- El ledger verifica cadena, idempotencia y rechazo de revisiones para el mismo corte.
- Research Operations, API y pantalla Operaciones publican la misma cola.
- Toda superficie confirma cero ejecución, red, cambios de código, broker y órdenes.
- Pruebas, Ruff, TypeScript, build, navegador y corrida real pasan.
