# ADR 0023 · Agentes especializados sobre evidencia sellada

## Estado

Aceptado para Atlas v0.19.

## Contexto

Un agente general con acceso libre a internet, archivos y código sería difícil de auditar y podría
convertir una investigación en acción. Atlas necesita ahorrar trabajo sin delegar autoridad.

## Decisión

Ejecutar cuatro roles con misiones y presupuestos fijos sobre una corrida mundial sellada. La capa
determinista selecciona evidencia y crea una propuesta; Ollama en loopback solo puede redactar JSON
citado. El validador rechaza citas fuera del paquete. Todas las propuestas requieren revisión
humana y un ledger encadenado conserva los intentos.

## Consecuencias

El modelo local puede acelerar síntesis sin credenciales ni red externa. Sus textos pueden ser
incompletos o equivocados y no constituyen evidencia: la propuesta base, las fuentes y la revisión
humana siguen siendo autoritativas. No existe ejecución autónoma.
