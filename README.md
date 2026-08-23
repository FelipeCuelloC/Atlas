# Atlas

Atlas es un sistema local de inteligencia para inversiones: convierte datos y documentos en
investigaciones reproducibles, señales evaluadas, decisiones trazables y, mucho más adelante,
operaciones simuladas o reales bajo controles estrictos.

La primera versión **no intenta adivinar el mercado**. Su propósito es construir el laboratorio
que nos permita medir con honestidad qué ideas funcionan, cuáles fallan y por qué.

## Capacidades actuales

Atlas contiene seis rutas verticales:

```text
laboratorio offline -> calidad -> señal rezagada -> simulación -> informe auditable
SEC/EDGAR -> caché con hash -> hechos y formularios -> DuckDB -> expediente empresarial
mercado EOD -> caché sin credencial -> calidad temporal -> DuckDB -> resumen trazable
hechos SEC -> corte as-of -> 5 años/8 trimestres -> pruebas -> paquete financiero auditable
fuentes mundiales -> grafo temporal -> eventos/relaciones -> exposición trazable -> auditoría
grafo sellado -> cuatro agentes Ollama -> propuestas citadas -> revisión humana obligatoria
pronóstico sellado -> paper prospectivo -> reconciliación independiente -> límites -> revisión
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

## Fase 4: operación paper controlada

Atlas v0.21 continúa la acumulación prospectiva sin conectar un bróker. Un ciclo actualiza la cartera
sombra, registra sesiones futuras válidas, repite la contabilidad con una implementación
independiente, verifica que no falten sesiones, aplica límites duros y mide cuánto falta para una
revisión humana:

```powershell
.\scripts\run-phase4.ps1
```

La pantalla **Operaciones** muestra sesiones elegibles, pronósticos maduros, discrepancias, límites,
kill switch y la compuerta de promoción. El umbral actual exige 63 sesiones por cada uno de tres
pronósticos, tres evaluaciones forward y 84 días calendario. Cumplirlo no activa trading: v0.21
mantiene bróker, ejecución real, promoción automática y órdenes deshabilitados.

Los roles sensibles ya no son etiquetas libres: `owner` y `risk_officer` se ligan a identidades
distintas del sistema operativo y solo se exponen fingerprints. La inscripción es consciente y no
se realiza durante el setup; consulta `atlas operator-status` y
[la especificación v0.21](docs/STAGE_21.md) antes de registrar personas.

Para recopilar evidencia diariamente se puede revisar y ejecutar
`scripts/install-phase4-task.ps1`. El instalador no se ejecuta durante el setup y la tarea solo corre
el ciclo paper. Consulta [las fundaciones v0.20](docs/STAGE_20.md) y
[el endurecimiento v0.21](docs/STAGE_21.md).

## Laboratorio cuantitativo

Atlas v0.16 conserva el torneo, el universo temporal, la capacidad, el Statistical Evidence Lab,
el ledger prospectivo, Research Operations, la cartera sombra y el Decision Journal, y añade una
Research Work Queue que deduplica y prioriza trabajo. Un worker local puede convertir hasta tres
propuestas elegibles en borradores citados y pendientes de revisión usando Ollama. También añade
un ledger de evaluación humana para medir utilidad, calidad de citas y tiempo ahorrado sin aceptar
borradores ni completar tareas. Antes de contactar al modelo, una compuerta determinista exige
relevancia mínima y permite diagnosticar la cola con cero llamadas a Ollama. Además, v0.15
inspecciona todas las candidatas y planifica solo un lote diverso por ticker y familia.

v0.16 cierra la Fase 2 con una cohorte histórica reproducible de veinte valores: excluye tickers
reciclados, verifica identidad y cobertura, conserva snapshots crudos, calcula nueve retornos
terminales y fuerza la liquidación cuando una posición desaparece. También añade optimización
walk-forward con límites de activo, sector, liquidez y volatilidad, más escenarios de spread,
impacto no lineal e intradía. La cohorte estadística sigue siendo retrospectiva y la curva intradía
es declarada, no observada. Ninguna corrida elige ganador, significancia, promoción o AUM
automáticamente:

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
.\scripts\run-stage12-local-drafts.ps1
.\scripts\run-stage14-evidence-preflight.ps1 -AsOf 2026-08-22
.\scripts\run-stage16-lifecycle-quant.ps1
```

Después de revisar manualmente un borrador puede registrarse feedback medible con
`.\scripts\run-draft-review.ps1`; consulta el contrato v0.13 antes de usarlo.
El preflight v0.15 puede repetirse en cualquier momento: no consume un intento del worker ni llama
al modelo. Además muestra qué tareas quedaron planificadas, diferidas o bloqueadas.

Los artefactos quedan en `.atlas-runtime\artifacts\quant\<run-id>`. `summary.json`,
`latest_portfolio.json`, `tournament.json`, `monitoring.json`, `universe_contract.json` y
`capacity.json`, `optimization.json`, `execution_impact.json`, `statistical_evidence.json` y
`forward_validation.json` están pensados para que el frontend
los lea sin duplicar lógica. Cada estrategia conserva decisiones, curva, posiciones, operaciones y
métricas en su propia subcarpeta. Un estado `research_ready` no significa `investment_ready`: el
snapshot actual conserva sesgo de supervivencia; la cohorte v0.16 lo controla dentro de la cobertura
del proveedor, pero no representa el mercado completo. ADV diario y curvas declaradas tampoco
equivalen a impacto real. No existe conexión con un bróker. Consulta el
[contrato de la etapa 3](docs/STAGE_3.md), el [contrato
v0.4](docs/STAGE_4.md), el [contrato v0.5](docs/STAGE_5.md) y el
[contrato v0.6](docs/STAGE_6.md), el [contrato v0.7](docs/STAGE_7.md), el
[contrato v0.8](docs/STAGE_8.md), el [contrato v0.9](docs/STAGE_9.md) y el
[contrato v0.10](docs/STAGE_10.md), el [contrato v0.11](docs/STAGE_11.md) y el
[contrato v0.12](docs/STAGE_12.md), el [contrato v0.13](docs/STAGE_13.md) y el
[contrato v0.14](docs/STAGE_14.md), el [contrato v0.15](docs/STAGE_15.md) y el
[cierre v0.16](docs/STAGE_16.md).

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
.\scripts\install-stage12-task.ps1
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
La tarea v0.12 llama solo al Ollama local con paquetes SEC sellados. Sus salidas son borradores
citados sin revisar: no acepta propuestas, no completa tareas y tampoco se instala automáticamente.
v0.13 no añade una tarea programada: la evaluación debe ser realizada y confirmada por una persona.
v0.14 tampoco instala una tarea: el preflight puede incorporarse al ciclo v0.12 cuando exista una
nueva cola sellada, y siempre permanece sin modelo ni red externa.
v0.15 comparte ese mismo comando y añade planificación; mostrar un lote no lo ejecuta.

## Inteligencia mundial

Atlas v0.19 integra World Bank, Wikidata, UN Comtrade y GDELT sin servicios premium. Construye un
grafo temporal de compañías, personas, valores, países, industrias, materias primas y eventos;
después calcula caminos de exposición con fuente, confianza y vigencia. El índice resultante es un
diagnóstico de presión, no una probabilidad, predicción o recomendación.

Una sola ejecución construye el grafo y llama a cuatro agentes especializados mediante Ollama
local. Todos los borradores quedan sin revisar y no completan trabajo ni modifican una tesis:

```powershell
.\scripts\run-stage19-world.ps1
```

Después de la primera descarga puede repetirse sin internet:

```powershell
.\scripts\run-stage19-world.ps1 -Offline
```

GDELT proporciona codificación automática CAMEO. Atlas limita el piloto a eventos entre actores de
dos países diferentes y los rotula como reportes que requieren verificación humana; conserva el
código y la URL originales. Consulta el [grafo temporal](docs/STAGE_17.md), la
[propagación de exposición](docs/STAGE_18.md) y el [cierre de la Fase 3](docs/STAGE_19.md).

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

Abre `http://127.0.0.1:5173/#/world`. El frontend usa `http://127.0.0.1:8765/api`, muestra un modo de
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
