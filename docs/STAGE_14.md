# Etapa 14 · Evidence Relevance Gate

## Objetivo

Atlas v0.14 impide gastar una llamada local al modelo cuando la evidencia sellada no guarda una
relación léxica mínima con la pregunta. La compuerta es determinista, auditable y se ejecuta antes
de Ollama; no evalúa la respuesta generada ni reemplaza la revisión humana.

El error real que motivó esta etapa era una coincidencia por subcadenas: `SEC` aparecía dentro de
`security` y `cybersecurity`, por lo que fragmentos de ciberseguridad podían desplazar estados
financieros. La política nueva tokeniza palabras exactas, normaliza plurales simples, elimina
términos genéricos, deduplica fragmentos y favorece contexto de estados financieros cuando la
pregunta contiene una magnitud financiera.

## Compuerta

Cada tarea conserva:

- términos específicos de la pregunta y términos realmente encontrados;
- score y razones por fragmento, incluida coincidencia de frase y contexto financiero;
- cobertura de términos, score máximo y umbrales configurados;
- estado `adequate`, `insufficient_relevance` o
  `insufficient_no_specific_question_terms`.

El worker solo puede invocar Ollama cuando el estado es `adequate`. Un resultado insuficiente falla
cerrado antes de consumir un intento o una llamada al modelo.

## Preflight sin modelo

```powershell
.\scripts\run-stage14-evidence-preflight.ps1 `
  -AsOf 2026-08-22 `
  -WorkRun work-20260822T210701274414Z-7180b8d1
```

El comando verifica cola, hashes, ticker y corte, pero no contacta a Ollama. Escribe un artefacto
content-addressed en `.atlas-runtime/artifacts/draft-preflight/<run-id>/` con `summary.json`,
`evidence_packages.json`, `audit.json`, `config.json` y `manifest.json`. Repetir los mismos insumos
devuelve el mismo artefacto.

La corrida real inicial quedó en `preflight-20260822-929ef34c`: tres tareas inspeccionadas, tres
listas, ninguna bloqueada, cobertura media 0,888889, cobertura mínima 0,666667 y cero solicitudes
al modelo o a internet externo.

## Límites honestos

La relevancia léxica es un filtro conservador, no verdad semántica. Puede bloquear sinónimos o
paráfrasis, y una palabra coincidente no demuestra que el fragmento responda la pregunta. Tampoco
verifica cálculos, hechos, interpretación, suficiencia documental ni calidad del borrador. Esas
responsabilidades permanecen en contratos posteriores y en la revisión humana v0.13.

## Definición de terminado

- Tokens exactos sustituyen coincidencias por subcadena.
- La selección es estable, deduplicada y no rellena cupos con fragmentos irrelevantes.
- Umbrales estrictos viven en la configuración del worker.
- El worker falla cerrado y el preflight reporta bloqueos sin llamar al modelo.
- Artefactos, manifiesto, replay idempotente, API de solo lectura y UI exponen el diagnóstico.
- Red externa, credenciales, broker, órdenes, recomendación y ejecución permanecen desactivados.

