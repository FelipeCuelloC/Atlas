# Etapa 21 · Identidad y continuidad operativa

## Resultado

Atlas v0.21 cierra dos barreras técnicas previas a cualquier revisión de piloto:

1. `operator_identity.py` liga los roles sensibles a la identidad del sistema operativo y conserva
   únicamente un fingerprint SHA-256 en un ledger append-only.
2. `session_continuity.py` demuestra si todas las valuaciones posteriores a la entrada simulada
   fueron capturadas a tiempo y con precios completos para cada posición.

Ambas capas forman parte de `phase4-run`. Una cadena inválida, una sesión faltante, cobertura
parcial o una identidad no inscrita bloquea la compuerta correspondiente. Nada habilita un bróker,
envía órdenes ni convierte backfill en evidencia prospectiva.

El ledger forward suprime además una emisión en una fecha posterior cuando estrategia, cartera,
decision date, configuración y hash del dataset son idénticos. Así, ejecuciones de fin de semana o
reintentos diarios no pueden inflar el número de pronósticos con copias del mismo snapshot.

## Contrato de continuidad

La fecha usada para abrir la cuenta no se cuenta como valuación: la continuidad empieza en la
primera fecha común de mercado estrictamente posterior a `entry_simulated`. Para cada pronóstico:

- las fechas esperadas proceden de precios almacenados para todos sus símbolos;
- una fecha presente solo para parte de la cartera se registra como hueco de datos y bloquea;
- una valuación elegible cuenta una sola vez;
- una captura tardía permanece visible pero no satisface la fecha esperada;
- toda fecha esperada sin valuación elegible se registra como faltante;
- el ledger paper y el ledger sombra se verifican antes de calcular el resultado.

La política real exige cero faltantes y captura de 100 %. La frescura general del mercado continúa
siendo una barrera separada de Research Operations, por lo que una ausencia total de ingesta no se
disfraza como una sesión continua.

## Inscripción consciente de operadores

El setup no inscribe identidades. Primero se revisa el estado saneado:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime operator-status
```

La primera persona liga `owner` a su sesión de Windows con una frase exacta:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime `
  operator-bootstrap --actor "owner-local" --confirmation "BOOTSTRAP ATLAS OWNER"
```

Una segunda persona debe iniciar sesión con otra cuenta del sistema operativo y solicitar riesgo:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime `
  operator-request --actor "risk-local" --role risk_officer `
  --reason "Separación independiente para revisar límites y evidencia"
```

Finalmente el owner vuelve a su propia sesión y aprueba el `request_id` mostrado:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime `
  operator-approve --request-id "<request-id>" --sponsor "owner-local" `
  --confirmation "APPROVE ATLAS ROLE"
```

El mismo SID/UID no puede ocupar ambos roles. Atlas no guarda ni muestra el SID, UID o nombre de la
cuenta; solo conserva el fingerprint, la garantía usada y las etiquetas elegidas por las personas.

## Estado real del 23 de agosto de 2026

La corrida `phase4-20260823T081540949420Z-5dda2ff2` verificó una cadena sombra y un pronóstico en
espera, sin fechas posteriores a la entrada que debieran haberse valuado. Por eso continuidad es
`continuous` con cero esperadas y cero faltantes; no es evidencia de rendimiento.

Los roles permanecen sin inscribir, la madurez permanece en cero, `pilot_authorized` es falso y
`orders_sent` es cero. La siguiente sesión real deberá ser capturada por el ciclo diario para
empezar a formar el historial que exige la Fase 4.

## Límite de la etapa

v0.21 endurece operación paper. No implementa un adaptador de bróker, autenticación remota,
custodia de capital ni trading real. Aun después de madurar y recibir dos aprobaciones, el estado
máximo sigue siendo `review_ready_execution_disabled`; cualquier piloto requerirá otra tarea
explícita y revisión humana separada.
