# ADR 0017 · Compuerta determinista de relevancia de evidencia

## Estado

Aceptado para Atlas v0.14.

## Contexto

La selección v0.12 contaba subcadenas. Una pregunta que incluía `SEC` podía puntuar muchas veces
`security` o `cybersecurity`, aunque esos fragmentos no aportaran a una pregunta financiera. JSON
válido y citas existentes no compensan una entrada temáticamente equivocada.

## Decisión

Separar relevancia de generación. Antes de invocar un modelo, Atlas aplica tokens canónicos
exactos, elimina términos genéricos, deduplica fragmentos y exige score y cobertura mínimos. El
detalle del ranking entra en el fingerprint del paquete. Para magnitudes financieras, el contexto
explícito de estados financieros recibe una bonificación declarada.

Añadir además un preflight content-addressed que ejecuta la misma validación sobre una cola sellada
sin consumir Ollama ni el ledger limitado de intentos. El worker falla cerrado; el preflight
conserva tareas insuficientes como resultados bloqueados para diagnóstico.

## Consecuencias

Atlas deja de confundir coincidencias parciales y puede medir suficiencia antes de gastar cómputo.
La política es explicable y reproducible, pero no entiende semántica completa: sinónimos,
paráfrasis y relaciones implícitas pueden quedar bloqueados. Por eso la compuerta no valida hechos,
no califica borradores y no produce recomendaciones.

## Criterio para ampliar

Una capa semántica futura deberá superar un conjunto prospectivo de tareas revisadas por personas,
mantener trazabilidad por fragmento y demostrar mejor precisión de recuperación sin relajar las
barreras temporales ni de seguridad.

