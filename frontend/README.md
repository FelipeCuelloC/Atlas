# Atlas Terminal frontend

Interfaz local React/Vite para la API de solo lectura de Atlas. El frontend nunca lee artefactos del
runtime ni secretos directamente. Si la API no está activa, muestra un modo demostración visible.
Quant Lab presenta el torneo comparable, la salud entre corridas y el linaje SEC de cada factor
fundamental sin seleccionar un ganador ni habilitar operaciones. v0.5 añade el estado del universo
temporal, escenarios de participación sobre ADV y sensibilidad común a costos altos.
v0.6 añade intervalos fuera de muestra, Sharpe deflactado y una corrección conjunta, siempre
marcados como diagnósticos retrospectivos sin significancia confirmatoria.
v0.7 muestra el ledger de señales emitidas y el progreso de horizontes que solo pueden madurar con
sesiones posteriores; nunca transforma un registro en una orden.
v0.8 conecta la pantalla Operaciones con salud, alertas e historial del coordinador local. Si ese
endpoint no responde, la tarjeta se identifica como demo aunque otras partes de la API funcionen.
v0.9 muestra la cuenta sombra, el notional, las entradas pendientes y el contador invariante de
órdenes enviadas. La tarjeta es informativa y no contiene botones de ejecución.
v0.10 añade a Evidence Explorer el scorecard del Decision Journal. Distingue API y demo, muestra
vacíos reales como vacíos y nunca convierte una muestra insuficiente en una afirmación.
v0.11 añade a Operaciones la cola de investigación con prioridad, capacidad y fuente real o demo.
La pantalla muestra explícitamente que las propuestas y candidaturas para Ollama no fueron
ejecutadas y no ofrece acciones mutables.

## Desarrollo

Desde la raíz del repositorio:

```powershell
.\scripts\run-api.ps1
.\scripts\run-frontend.ps1
```

La interfaz queda en `http://127.0.0.1:5173`. Para usar otra API define
`VITE_ATLAS_API_URL` antes de iniciar Vite.

## Límites

- Investigación únicamente.
- No genera recomendaciones de inversión.
- No puede enviar órdenes ni mutar el runtime.
- Las cifras del modo demostración están marcadas y no son datos actuales.
