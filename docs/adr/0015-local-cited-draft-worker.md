# ADR 0015 · Worker local de borradores citados

## Estado

Aceptado para Atlas v0.12.

## Contexto

v0.11 separó las propuestas delegables de su ejecución. El siguiente incremento debe ahorrar
trabajo de lectura sin convertir un modelo generativo en autoridad ni permitir que contenido SEC,
prompts o respuestas muten el sistema.

## Decisión

Adoptar un worker estrecho que consume solo la capacidad `local_llm_cited_draft`, valida un paquete
de evidencia local sellado, llama exclusivamente a Ollama en loopback y exige JSON con citas a los
fragmentos suministrados. El modelo puede redactar; los controles deterministas seleccionan,
limitan, validan, auditan y deciden si el resultado se conserva como borrador.

El worker carece de adaptadores de navegador, repositorios, archivos arbitrarios, credenciales,
broker y órdenes. Todo resultado permanece sin revisar y no cambia el estado de la tarea. El ledger
permite como máximo dos intentos por cola y únicamente cuando el primero produjo cero borradores.

## Consecuencias

Atlas ya puede delegar lectura acotada a la laptop con costo marginal cero y procedencia completa.
La calidad semántica de `qwen3:4b` sigue siendo una limitación: una cita válida demuestra linaje, no
que la interpretación sea correcta. La revisión humana continúa siendo obligatoria.

## Criterio para ampliar

Aceptar o rechazar borradores requerirá identidad humana, registro explícito de la decisión y una
API mutable separada. Dar acceso a nuevas herramientas requerirá otro contrato de permisos y pruebas
de aislamiento; no se heredará de este worker.
