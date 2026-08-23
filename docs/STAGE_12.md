# Etapa 12 · Local Research Draft Worker

## Objetivo

Atlas v0.12 ejecuta únicamente propuestas `local_llm_cited_draft` ya selladas por la Research Work
Queue. Ollama recibe un paquete pequeño de fragmentos SEC almacenados localmente y devuelve un
borrador estructurado con citas. El resultado siempre queda como `pending_human_review`: no acepta
la tarea, no completa trabajo, no recomienda y no opera.

## Frontera de confianza

- El worker solo acepta `http://127.0.0.1`, `localhost` o `::1` y usa el modelo local configurado.
- La cola, el resumen de investigación y `evidence.csv` deben existir dentro del runtime.
- Ruta, ticker, corte y SHA-256 se validan antes de invocar el modelo.
- Los fragmentos son datos no confiables, nunca instrucciones. La salida debe cumplir el esquema
  JSON y cada observación debe citar un `fragment_id` incluido en el paquete.
- El límite predeterminado es tres tareas, cuatro fragmentos y 600 caracteres por fragmento.
- Un error del modelo produce un rechazo visible. Solo se permite un segundo lote con configuración
  distinta cuando el primero creó cero borradores; después la cola queda sellada.

Una cola v0.12 incorpora el hash de `evidence.csv` directamente. La cola real heredada de v0.11 se
puede consumir una vez verificando y sellando ese hash al crear el lote; queda marcada como
`batch_sealed_legacy_queue` para que la diferencia sea explícita.

## Artefactos y ledger

Cada corrida vive en `.atlas-runtime/artifacts/drafts/<run-id>/`:

- `summary.json`: modelo, intento, conteos y barreras de seguridad;
- `drafts.json`: borradores sin revisar y sus citas;
- `errors.json`: respuestas rechazadas sin reintento automático;
- `evidence_packages.json`: hashes y fragmentos exactos enviados;
- `audit.json`, `config.json` y `manifest.json`: controles, contrato e integridad.

`state/research_drafts.jsonl` es append-only, encadenado e idempotente. Repetir exactamente una
corrida devuelve el mismo artefacto sin volver a llamar a Ollama.

## Ejecución

El ciclo completo recomendado es:

```powershell
.\scripts\run-stage12-local-drafts.ps1 -AsOf 2026-08-22
```

Para consumir una cola concreta sin repetir el resto del ciclo:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime research-drafts `
  --as-of 2026-08-22 --work-run <work-run-id> --config config\research_drafts.json
```

La tarea de Windows es opcional y no se instala sola:

```powershell
.\scripts\install-stage12-task.ps1 -At '21:30'
```

## Fuera de alcance

- Aceptar borradores o cerrar tareas sin una futura interfaz humana autenticada.
- Buscar evidencia en internet, usar credenciales o modificar código.
- Calcular valoración, señales, tamaño de posición o recomendaciones.
- Conectarse a un broker, enviar órdenes o habilitar trading.

## Definición de terminado

- Selección determinista y limitada desde una cola sellada.
- Evidencia cerrada, hash verificado, corte temporal y citas validadas.
- Salida estructurada, revisión humana obligatoria e idempotencia demostrada.
- Un único reintento correctivo y ledger de ambos intentos.
- Research Operations, API y Operaciones publican el mismo estado.
- Cero red externa, cambios de código, credenciales, broker, órdenes y tareas completadas.
- Tests, Ruff, TypeScript, build, navegador y corrida real con Ollama pasan.
