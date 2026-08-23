# Atlas

Atlas es un sistema local de inteligencia para inversiones: convierte datos y documentos en
investigaciones reproducibles, señales evaluadas, decisiones trazables y, mucho más adelante,
operaciones simuladas o reales bajo controles estrictos.

La primera versión **no intenta adivinar el mercado**. Su propósito es construir el laboratorio
que nos permita medir con honestidad qué ideas funcionan, cuáles fallan y por qué.

## Capacidades actuales

Atlas contiene cuatro rutas verticales:

```text
laboratorio offline -> calidad -> señal rezagada -> simulación -> informe auditable
SEC/EDGAR -> caché con hash -> hechos y formularios -> DuckDB -> expediente empresarial
mercado EOD -> caché sin credencial -> calidad temporal -> DuckDB -> resumen trazable
hechos SEC -> corte as-of -> 5 años/8 trimestres -> pruebas -> paquete financiero auditable
```

La simulación usa precios sintéticos claramente identificados. El expediente empresarial usa datos
oficiales de SEC, pero presenta hechos tal como fueron reportados: no emite recomendaciones ni se
conecta a un bróker.

## Puesta en marcha (Windows)

```powershell
C:\Users\felip\Python312\python.exe -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m atlas_finance doctor
.\.venv\Scripts\python.exe -m atlas_finance demo
.\.venv\Scripts\python.exe -m pytest
```

Al terminar, abre el archivo `report.html` cuya ubicación aparece en pantalla.

Como alternativa, `scripts/setup.ps1` prepara y verifica todo; después basta ejecutar:

```powershell
.\scripts\run-demo.ps1
```

## Primer expediente empresarial real

SEC exige que las herramientas automáticas se identifiquen con una aplicación y un correo de
contacto. La variable solo vive en la terminal actual y no se guarda en Git:

```powershell
$env:SEC_USER_AGENT = "Atlas Research nombre@dominio.com"
.\scripts\run-company.ps1 AAPL
```

El comando descarga únicamente el índice ticker/CIK, el historial reciente de formularios y los
hechos XBRL de la empresa. Conserva la respuesta original, su hash SHA-256 y la hora de observación;
después genera:

```text
.atlas-runtime\
├── raw\sec\                         # respuestas originales y metadatos
├── data\atlas.duckdb                # empresas, formularios y hechos normalizados
└── artifacts\companies\AAPL\...    # HTML, CSV y manifiesto de procedencia
```

Para repetir el análisis sin red usando la caché:

```powershell
.\scripts\run-company.ps1 AAPL -Offline
```

Para ver las investigaciones y expedientes más recientes:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance status
```

Consulta [el contrato de datos SEC](docs/SEC_DATA_CONTRACT.md) antes de interpretar cifras.

## Estados financieros normalizados

Después de crear el expediente SEC, Atlas puede convertir sus hechos XBRL en una historia financiera
larga con corte temporal explícito:

```powershell
.\scripts\run-financials.ps1 AAPL -AsOf 2026-08-21
```

El resultado conserva un índice de fuentes, cifras normalizadas, ratios con fórmulas e insumos,
conflictos, alertas y pruebas. La taxonomía inicial es deliberadamente parcial y no habilita todavía
una recomendación o DCF. Consulta [el contrato financiero](docs/FINANCIAL_DATA_CONTRACT.md) para
interpretar unidades y derivaciones.

## Precios diarios reales

El proveedor predeterminado es Tiingo EOD. Su plan individual gratuito cubre holgadamente los diez
emisores piloto y entrega histórico, cierre ajustado, dividendos y splits. Crea una cuenta gratuita,
copia el token y guárdalo cifrado con Windows DPAPI:

```powershell
.\scripts\set-tiingo-key.ps1
.\scripts\run-prices.ps1 AAPL
```

El prompt oculta la clave. El archivo cifrado queda bajo `.atlas-runtime`, fuera de Git, y los
scripts nunca imprimen el valor. Como alternativa temporal, la variable
`TIINGO_API_KEY` de la sesión tiene prioridad sobre el archivo local.

Tiingo siempre queda identificado como serie con OHLCV bruto, cierre ajustado y acciones
corporativas. La regla temporal es `next_bar`. Atlas solo declara una investigación
`research_grade` cuando existen al menos diez años y campos corporativos completos. Una vez creada
la caché, puede repetirse sin red:

```powershell
.\scripts\run-prices.ps1 AAPL -Offline
```

Alpha Vantage sigue disponible como alternativa explícita con
`-Provider alpha-vantage`; su modalidad ajustada puede exigir un plan pago.

Para completar de una vez los diez emisores, regenerar las investigaciones, actualizar el terminal
y ejecutar la auditoría:

```powershell
.\scripts\run-stage2-free-data.ps1
```

Consulta [el contrato de mercado](docs/MARKET_DATA_CONTRACT.md) y el diseño de
[Atlas Analyst Workbench](docs/STAGE_2.md).

## Investigación unificada

Una vez guardados el expediente SEC y, de ser posible, los precios del ticker:

```powershell
.\scripts\run-research.ps1 AAPL -AsOf 2026-08-21
```

El comando añade el último 10-K, 10-Q y 8-K disponible al corte, crea fragmentos citables y combina
mercado, estados, ratios, alertas y preguntas abiertas en un reporte HTML. También genera un
`thesis.json` deliberadamente vacío: ninguna tesis o recomendación se inventa sin revisión humana.
La ejecución puede repetirse con `-Offline` después de poblar la caché. Consulta el
[contrato de evidencia documental](docs/DOCUMENT_EVIDENCE_CONTRACT.md).

La investigación incluye una sensibilidad determinista —no un precio objetivo— con supuestos
editables en `config/valuation_scenarios.json`. También compara snapshots para explicar formularios
nuevos y desviaciones materiales. Consulta el
[contrato de analítica y monitoreo](docs/ANALYTICS_MONITORING_CONTRACT.md).

Para agregar una hipótesis humana que Atlas pueda medir en las versiones siguientes:

```powershell
.\scripts\run-thesis-add.ps1 AAPL `
  -Statement "El margen operativo se mantiene por encima de 25%" `
  -Metric operating_margin -Operator '>=' -Threshold 25 -Deadline 2027-12-31 `
  -Confidence 0.65
```

`-Confidence` registra una probabilidad humana previa entre 0,01 y 0,99. Puede omitirse, pero la
hipótesis no participará en métricas de calibración hasta haber nacido con una probabilidad
explícita. Atlas nunca la infiere retrospectivamente.

## Watchlist diaria y Ollama

Atlas incluye un piloto de diez compañías no financieras. Este comando revisa lo disponible,
actualiza las fuentes cuando hay credenciales y crea tareas para cualquier hueco:

```powershell
.\scripts\run-daily.ps1
```

Ollama solo redacta borradores citados a partir de fragmentos SEC. Sus salidas quedan sin revisar y
no pueden calcular, recomendar ni operar. Por defecto trabaja solo si existen cambios materiales;
usa `-OllamaAll` para forzar las diez lecturas. Para una corrida sin red usa `-Offline`; para instalar
una tarea diaria de Windows, revisa y ejecuta `scripts/install-daily-task.ps1`. Consulta el
[contrato de delegación local](docs/OLLAMA_DELEGATION_CONTRACT.md).

## Terminal y auditoría

Genera y abre el panel local de watchlist, investigaciones y tesis:

```powershell
.\scripts\run-terminal.ps1
```

La auditoría convierte la definición de terminado en controles medibles y declara cada hueco:

```powershell
.\scripts\run-stage2-audit.ps1
```

Consulta el [universo y los criterios del piloto](docs/PILOT_10_COMPANIES.md). Un estado
`incomplete` significa que faltan fuentes o cobertura; nunca se maquilla como éxito.

## Laboratorio cuantitativo

Atlas v0.11 conserva el torneo, el universo temporal, la capacidad, el Statistical Evidence Lab,
el ledger prospectivo, Research Operations, la cartera sombra y el Decision Journal, y añade una
Research Work Queue que deduplica y prioriza trabajo sin ejecutarlo. El piloto
actual sigue marcado como snapshot retroproyectado y el cohorte estadístico como retrospectivo:
Atlas no finge que ya adquirimos delistings ni que registrar una prueba después de ver resultados
la convierte en confirmatoria. Ninguna corrida elige ganador, significancia, promoción o AUM automáticamente:

```powershell
.\scripts\run-stage3-quant.ps1
.\scripts\run-stage4-tournament.ps1
.\scripts\run-stage5-capacity.ps1
.\scripts\run-stage6-evidence.ps1
.\scripts\run-stage7-forward-validation.ps1
.\scripts\run-stage8-research-ops.ps1
.\scripts\run-stage9-shadow-portfolio.ps1
.\scripts\run-stage10-decision-journal.ps1
.\scripts\run-stage11-work-queue.ps1
```

Los artefactos quedan en `.atlas-runtime\artifacts\quant\<run-id>`. `summary.json`,
`latest_portfolio.json`, `tournament.json`, `monitoring.json`, `universe_contract.json` y
`capacity.json`, `statistical_evidence.json` y `forward_validation.json` están pensados para que el frontend
los lea sin duplicar lógica. Cada estrategia conserva decisiones, curva, posiciones, operaciones y
métricas en su propia subcarpeta. Un estado `research_ready` no significa `investment_ready`: el
universo actual aún tiene sesgo de supervivencia y el ADV diario no representa impacto real. No
existe conexión con un bróker. Consulta el [contrato de la etapa 3](docs/STAGE_3.md), el [contrato
v0.4](docs/STAGE_4.md), el [contrato v0.5](docs/STAGE_5.md) y el
[contrato v0.6](docs/STAGE_6.md), el [contrato v0.7](docs/STAGE_7.md), el
[contrato v0.8](docs/STAGE_8.md), el [contrato v0.9](docs/STAGE_9.md) y el
[contrato v0.10](docs/STAGE_10.md) y el [contrato v0.11](docs/STAGE_11.md).

Después de revisar el script, puede instalarse una tarea de Windows que ejecute diariamente el
torneo sobre los datos ya almacenados:

```powershell
.\scripts\install-stage4-task.ps1
.\scripts\install-stage5-task.ps1
.\scripts\install-stage6-task.ps1
.\scripts\install-stage7-task.ps1
.\scripts\install-stage8-task.ps1
.\scripts\install-stage9-task.ps1
.\scripts\install-stage10-task.ps1
.\scripts\install-stage11-task.ps1
```

Las tareas no se instalan solas. Sin parámetros, v0.8 procesa el almacén existente; con
`-RefreshResearch` ejecuta primero la actualización diaria usando únicamente las credenciales
locales ya configuradas. Una condición crítica registra diagnóstico y termina sin lanzar Quant Lab.
La tarea v0.9 añade después la conciliación nocional: nunca carga credenciales de broker ni envía
órdenes.
La tarea v0.10 sella además el scorekeeping de hipótesis; no inventa datos cuando la muestra está
vacía y tampoco se instala automáticamente.
La tarea v0.11 crea únicamente propuestas trazables. Identifica borradores candidatos para Ollama,
pero no llama al modelo, no usa red, no cambia código y tampoco se instala automáticamente.

## Conectar el frontend local

Atlas proyecta terminal, expedientes, evidencia, experimentos y auditorías mediante una API de
solo lectura que escucha exclusivamente en tu propia laptop:

```powershell
.\scripts\run-api.ps1
```

Instala una sola vez las dependencias de la interfaz y arráncala en una segunda terminal:

```powershell
.\scripts\setup-frontend.ps1
.\scripts\run-frontend.ps1
```

Abre `http://127.0.0.1:5173`. El frontend usa `http://127.0.0.1:8765/api`, muestra un modo de
demostración explícito cuando la API no está disponible y no necesita acceso directo a DuckDB,
rutas de Windows ni credenciales. Consulta el [contrato de la API local](docs/LOCAL_API_CONTRACT.md)
y la [guía del frontend](frontend/README.md).

## Una sola carpeta local

Todo Atlas vive dentro de una sola carpeta local. El código puede subirse a GitHub, mientras que el
entorno y el estado operativo permanecen en subcarpetas ignoradas por Git:

```text
C:\Users\felip\Desktop\Atlas\
├── src\                       # código que sí va a GitHub
├── .venv\                     # entorno local, ignorado
└── .atlas-runtime\            # datos e informes, ignorados
    ├── data\atlas.duckdb
    └── artifacts\runs\<run-id>\
```

Para separar los datos en el futuro, todavía puedes definir `ATLAS_HOME`:

```powershell
$env:ATLAS_HOME = "D:\AtlasData"
.\scripts\run-demo.ps1
```

## Principios

- Local primero y reproducible.
- Cada dato, transformación, modelo y decisión debe tener procedencia.
- Separación absoluta entre investigación y ejecución.
- Evaluación temporal sin fuga de información y con costos.
- Nada opera dinero real sin una aprobación humana explícita y límites independientes.
- Los repositorios descargados son referencias o dependencias candidatas; no se copian completos.

Consulta [la arquitectura](docs/ARCHITECTURE.md), [el objetivo de hoy](docs/TODAY.md) y
[el registro de componentes](docs/COMPONENT_REGISTRY.md).

> Atlas es software de investigación. No constituye asesoría financiera ni promete rendimientos.
