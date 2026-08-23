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
v0.12 añade el último lote del worker local: modelo, intentos, borradores, rechazos y citas. Cada
borrador permanece pendiente de revisión y la pantalla conserva en cero aceptación, tareas
completadas y órdenes.
v0.13 añade el Human Review Bench. Cuando todavía no hay feedback muestra un vacío real conectado a
la API; cuando lo hay, presenta veredictos y tiempo ahorrado sin ofrecer controles de escritura ni
permitir que el modelo se califique a sí mismo.
v0.14 añade una franja compacta de Evidence Gate al worker local. Muestra tareas listas y
bloqueadas desde el preflight real, junto con el contador invariante de cero llamadas al modelo.
v0.15 extiende esa franja con el lote planificado sobre toda la cola. Distingue tareas relevantes,
planificadas y bloqueadas sin presentar una propuesta como ejecución.
v0.16 amplía Quant Lab con la curva optimizada, restricciones walk-forward, escenarios de impacto
y evidencia de ciclo de vida. La tarjeta de universo distingue el snapshot limitado de la cohorte
histórica y muestra retornos terminales y liquidaciones forzadas reales.
v0.19 añade World Intelligence: integridad y fuentes del grafo, presión diagnóstica, eventos CAMEO
reportados, dependencias comerciales y cuatro agentes pendientes de revisión. Los previews son
acotados; las tablas grandes permanecen paginadas en la API. La vista afirma explícitamente que el
índice no es una probabilidad y mantiene recomendación, aceptación y órdenes en cero.
v0.20 añade a Operaciones la compuerta de Fase 4: sesiones prospectivas, madurez, reconciliación
independiente, límites, kill switch y aprobaciones. Es una proyección de solo lectura; incluso el
estado final de revisión conserva ejecución real deshabilitada.
v0.21 muestra continuidad de sesiones e inscripción de identidades sensibles. Una captura perdida
o un rol no inscrito aparece como barrera; la interfaz sigue sin endpoints mutables.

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
