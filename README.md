# Atlas

Atlas es un sistema local de inteligencia para inversiones: convierte datos y documentos en
investigaciones reproducibles, señales evaluadas, decisiones trazables y, mucho más adelante,
operaciones simuladas o reales bajo controles estrictos.

La primera versión **no intenta adivinar el mercado**. Su propósito es construir el laboratorio
que nos permita medir con honestidad qué ideas funcionan, cuáles fallan y por qué.

## Objetivo de la jornada 1

Ejecutar de extremo a extremo, sin claves ni internet:

```text
datos reproducibles -> controles de calidad -> señal rezagada
-> simulación con costos -> DuckDB -> informe HTML auditable
```

El flujo usa precios sintéticos claramente identificados como demostración. No emite recomendaciones
ni se conecta a un bróker.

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
