# Atlas

### Sistema operativo privado, local y auditable de inteligencia para inversiones

[![CI](https://github.com/FelipeCuelloC/Atlas/actions/workflows/ci.yml/badge.svg)](https://github.com/FelipeCuelloC/Atlas/actions/workflows/ci.yml)
![Version](https://img.shields.io/badge/version-0.27.0-35d0aa)
![Python](https://img.shields.io/badge/Python-3.12-3776ab)
![Estado](https://img.shields.io/badge/estado-research--only-f4c95d)
![Trading real](https://img.shields.io/badge/trading%20real-deshabilitado-e66b6b)

Atlas reúne datos empresariales, mercado, documentos, investigación cuantitativa, inteligencia
mundial, memoria temporal y agentes locales en un solo laboratorio reproducible. Su objetivo no es
“adivinar la bolsa”, sino construir una ventaja de investigación que pueda medirse, refutarse y
mejorarse sin perder procedencia ni control de riesgo.

La visión de largo plazo combina tres ideas:

- la profundidad de una plataforma de datos y decisiones basada en entidades, relaciones y linaje;
- la velocidad de un terminal financiero que permita explorar, comparar y reaccionar;
- una fábrica privada de investigación que trabaje continuamente, delegue tareas acotadas a modelos
  locales y aprenda de resultados reales bajo supervisión humana.

> **Estado de seguridad:** Atlas es software de investigación. No constituye asesoría financiera,
> no promete rendimientos, no contiene un adaptador de bróker y no puede enviar órdenes reales.

## La meta

Construir un escritorio de inversión capaz de convertir información heterogénea en decisiones
explicables y carteras evaluadas con honestidad temporal:

```text
información -> evidencia verificable -> hipótesis -> experimento -> decisión -> resultado -> aprendizaje
```

El éxito de Atlas no se medirá por la cantidad de modelos instalados ni por un backtest llamativo.
Se medirá por calidad de datos, rendimiento verdaderamente fuera de muestra después de costos,
calibración de pronósticos, control de pérdidas, estabilidad operativa y tiempo humano ahorrado.

La ambición final es un equipo de investigación aumentado que pueda trabajar durante horas sin
supervisión continua, pero que nunca pueda convertir una propuesta del modelo en movimiento de
capital sin atravesar controles deterministas y aprobación humana.

## Dónde estamos

**Corte del estado: 4 de octubre de 2026 · Atlas v0.27.0**

La [etapa 27](docs/STAGE_27.md) incorpora una base académica común: 13 papers candidatos,
16 fichas de métodos y ocho PDFs locales disponibles en esta instalación. Biblioteca permite
buscar, importar y leer versiones por hash y página sin conexión. La navegación agrupa Inicio,
Investigación, Conocimiento y Operación; Economic Brain dispone de pantalla propia. Las fichas
separan implementación, validación y límites. Las evaluaciones integrales y el estado editorial
siguen pendientes: citar un paper no demuestra una ventaja ni replica su resultado.
El [ADR 0032](docs/adr/0032-academic-foundation-and-local-pdf-library.md) explica la arquitectura.

La [etapa 26](docs/STAGE_26.md) añade igual peso como referencia del torneo y una comparación
prospectiva propia, sin sustituir la estrategia principal ni la evidencia anterior. Quant muestra
al menos 328 intentos conocidos y se abstiene del porcentaje corregido porque faltan retornos
comparables de toda la búsqueda. Economic Brain incorpora cinco contratos de eventos y horizontes
6/12/24/48 meses, con funciones matemáticas probadas; todavía no tiene modelos macro ajustados,
probabilidades en vivo ni red causal entrenada. El [ADR 0031](docs/adr/0031-prospective-reference-and-economic-brain.md)
documenta estas fronteras.

| Dimensión | Estado verificable |
|---|---|
| Fases 0–1 | Cerradas: cimientos de datos y Analyst Workbench local |
| Fase 2 | Cerrada en alcance `research-only`: laboratorio cuantitativo y Research Operations |
| Fase 3 | Cerrada en alcance `research-only`: grafo temporal e inteligencia mundial |
| Fase 4 | **En curso:** infraestructura paper terminada; acumulación prospectiva pendiente |
| Evidencia paper | Cero sesiones efectivas en el diagnóstico previo al ciclo; el registro de entrada se conserva pero se excluye |
| Madurez | 0/3 pronósticos maduros y 0/3 evaluaciones forward admisibles para promoción; dos evaluaciones completas aún sin madurez paper |
| Identidad local | `owner` inscrito en la instalación principal; `risk_officer` independiente pendiente |
| Ciclo actual | Desbloqueado el 3 de octubre: cuarentena firmada de 15 pronósticos, retiro de 5 cuentas y dos ciclos reales completos |
| Reinicio de evidencia | La evidencia prospectiva empieza de nuevo con el primer pronóstico posterior al desbloqueo; un pronóstico por decisión y cierre de cuenta a 63 sesiones |
| Reconciliación | Artefactos verificados contra puntas actuales; un ciclo antiguo no certifica el estado actual |
| Ejecución | Bróker inexistente, trading real deshabilitado y cero órdenes enviadas |

El software de Fase 4 ya puede observar una cartera sombra, registrar sesiones futuras, reconstruir
su contabilidad, detectar huecos, aplicar límites y evaluar una compuerta de promoción. Lo que falta
no puede resolverse con más backfill: Atlas debe atravesar sesiones de mercado futuras y conservar
evidencia continua.

El estado de cada instalación vive fuera de Git. Puede consultarse en cualquier momento con:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime operator-status
.\scripts\run-phase4.ps1 -ReadOnly
```

`-ReadOnly` consulta cadenas, continuidad y cobertura por posición sin escribir evidencia.
Sin ese parámetro, el script ejecuta un ciclo paper y añade evidencia y artefactos locales.
La [etapa 22](docs/STAGE_22.md) documenta el diagnóstico y sus límites: calendario NYSE
2026–2027 versionado, capturas posteriores a entrada, recapturas conservadoras y bloqueo de
evidencia obsoleta. Una cotización global reciente no garantiza retornos disponibles para cada
posición. La cuarentena de pronósticos y el ciclo de vida de las cuentas paper están en el
[ADR 0027](docs/adr/0027-forecast-quarantine-and-account-lifecycle.md).

## Qué puede hacer hoy

| Área | Capacidad actual | Frontera de confianza |
|---|---|---|
| Inteligencia empresarial | Expedientes SEC/EDGAR, hechos XBRL, formularios, estados y ratios con corte temporal | Los hechos reportados no equivalen a una recomendación |
| Mercado | Precios EOD, ajustes, dividendos, splits, calidad, caché y linaje | El proveedor y la base de ajuste siempre quedan declarados |
| Research Workbench | Evidencia documental citable, escenarios, alertas, tesis versionadas y watchlist | Toda conclusión y tesis requiere juicio humano |
| Quant Lab | Walk-forward, folds purgados, costos, factores, torneo, estrés, capacidad y optimización robusta | `research_ready` no significa `investment_ready` |
| Evidencia prospectiva | Ledger forward encadenado, causal e idempotente | Solo sesiones posteriores pueden madurar un pronóstico |
| Research Operations | Salud, frescura, locks, heartbeat, alertas e historial de ejecuciones | Puede bloquear o proponer; no puede reparar ni operar |
| Cartera sombra | Entradas nocionales, fricción, valuaciones y replay contable | No importa credenciales ni código de bróker |
| Decision Journal | Scorekeeping de hipótesis humanas con Brier y log-loss | No inventa probabilidad ni resolución ausente |
| Agentes locales | Borradores Ollama sobre evidencia sellada y citas verificadas | No aceptan tareas, cambian código ni se autoevalúan |
| Inteligencia mundial | Grafo temporal, comercio, eventos y caminos explicables de exposición | La presión es diagnóstica; no es probabilidad ni señal |
| Operación paper | Continuidad, reconciliación independiente, límites, kill switch y separación de roles | El máximo estado es `review_ready_execution_disabled` |
| Terminal local | Control Center, empresas, evidencia, Quant Lab, World Intelligence y operaciones | API solo en loopback; lanza únicamente los cinco trabajos del catálogo |

El piloto empresarial inicial cubre **AAPL, MSFT, GOOGL, AMZN, META, NVDA, COST, HD, UNH y CAT**.
Se excluyeron deliberadamente bancos, aseguradoras financieras y REITs hasta contar con contratos
sectoriales apropiados. Consulta los [criterios del piloto](docs/PILOT_10_COMPANIES.md).

## Lo que Atlas no afirma

- No predice con certeza el precio futuro de una acción.
- No convierte correlación histórica en causalidad ni rentabilidad esperada.
- No selecciona automáticamente un “ganador” entre estrategias.
- No trata una corrida retrospectiva como evidencia prospectiva.
- No suma eventos correlacionados como probabilidades independientes.
- No permite que un LLM apruebe su propio trabajo.
- No sustituye sesiones omitidas por backfill para aparentar madurez.
- No puede conectarse a un bróker ni custodiar capital en v0.26.

## Arquitectura

Atlas es un monolito modular local: suficientemente sencillo para una laptop, con fronteras que
permiten separar servicios cuando exista una necesidad medida.

```mermaid
flowchart LR
    subgraph Fuentes
        SEC[SEC / EDGAR]
        MKT[Tiingo EOD]
        WB[World Bank]
        WD[Wikidata]
        UN[UN Comtrade]
        GD[GDELT]
    end

    subgraph Nucleo[Atlas Core]
        ING[Ingesta idempotente]
        DATA[(DuckDB + archivos)]
        QA[Calidad, tiempo y linaje]
        RES[Investigación y evidencia]
        QUANT[Quant Lab]
        WORLD[Grafo temporal mundial]
        OPS[Research Operations]
        RISK[Paper, reconciliación y riesgo]
    end

    subgraph Experiencia
        API[API local de solo lectura]
        UI[Atlas Terminal]
        HUMAN[Revisión humana]
        OLLAMA[Ollama local]
    end

    SEC --> ING
    MKT --> ING
    WB --> ING
    WD --> ING
    UN --> ING
    GD --> ING
    ING --> DATA --> QA
    QA --> RES
    QA --> QUANT
    QA --> WORLD
    RES --> OPS
    QUANT --> OPS
    WORLD --> RES
    OPS --> RISK
    RES <--> OLLAMA
    RES --> API
    QUANT --> API
    WORLD --> API
    RISK --> API --> UI --> HUMAN
    HUMAN -. aprobación explícita .-> RISK
```

### Capas

1. **Fuentes:** adaptadores pequeños y reemplazables.
2. **Ingesta:** captura idempotente de payload, publicación, observación y hash.
3. **Almacén:** DuckDB para consulta local y archivos inmutables para evidencia.
4. **Calidad y linaje:** barreras fail-closed antes de investigar.
5. **Investigación:** documentos, features, señales, modelos y experimentos.
6. **Memoria:** tesis, entidades, relaciones y eventos con vigencia temporal.
7. **Riesgo y cartera:** restricciones independientes de quien propone la idea.
8. **Operación:** coordinación, alertas, continuidad y conciliación.
9. **Terminal:** explicación y observación; nunca lógica financiera oculta.
10. **Ejecución:** frontera aislada que todavía no existe en esta versión.

Cada artefacto importante conserva fuente, configuración, corte temporal, manifiesto y hashes. La
[arquitectura completa](docs/ARCHITECTURE.md) y las [decisiones ADR](docs/adr/) explican por qué.

## Roadmap completo

Leyenda: ✅ cerrado en su alcance declarado · 🟡 en curso · ⬜ futuro condicionado.

| Fase | Objetivo | Estado | Resultado |
|---|---|---:|---|
| 0 · Cimientos confiables | Datos locales, temporalidad, manifiestos, SEC y mercado | ✅ | Base reproducible y auditable |
| 1 · Analista aumentado | Expediente, estados, documentos, tesis y terminal | ✅ | Analyst Workbench local |
| 2 · Laboratorio cuantitativo | Evaluación causal, capacidad, evidencia, operación de research y agentes locales | ✅ | Cerrada como `research-only` |
| 3 · Inteligencia mundial | Grafo temporal, exposición y célula de agentes especializados | ✅ | Cerrada como `research-only` |
| 4 · Operación controlada | Paper continuo, reconciliación, límites, identidad y madurez | 🟡 | Código operativo; evidencia futura en acumulación |
| 5 · Piloto mínimo reversible | Integración sandbox, ciclo de órdenes y microcapital con doble aprobación | ⬜ | Solo tras cerrar Fase 4 y una tarea explícita |
| 6 · Portfolio Intelligence OS | Multi-estrategia, atribución, escenarios, riesgo agregado y capital budgeting | ⬜ | Escala disciplinada, no complejidad por sí misma |
| 7 · Fábrica continua de investigación | Radar de fuentes/repositorios, memoria ampliada y agentes que proponen mejoras | ⬜ | Aprendizaje operativo medido y revisable |
| 8 · Plataforma escalable | Workers distribuidos opcionales, colaboración, permisos y observabilidad avanzada | ⬜ | Migrar fuera de la laptop solo cuando las métricas lo exijan |

### Entregas 1–21

| Entrega | Hito | Resultado |
|---:|---|---|
| 1 | [Laboratorio offline](docs/TODAY.md) | Precios sintéticos rotulados, calidad, señal rezagada, simulación e informe |
| 2 | [Atlas Analyst Workbench](docs/STAGE_2.md) | SEC, mercado, financials, evidencia, tesis y terminal |
| 3 | [Laboratorio cuantitativo](docs/STAGE_3.md) | Primera línea base causal con walk-forward y costos |
| 4 | [Torneo y vigilancia](docs/STAGE_4.md) | Registro de estrategias, fundamentales point-in-time y degradación |
| 5 | [Universo temporal y capacidad](docs/STAGE_5.md) | Membresía efectiva, ADV y robustez de fricción |
| 6 | [Statistical Evidence Lab](docs/STAGE_6.md) | OOS purgado, bootstrap por bloques y búsqueda múltiple |
| 7 | [Forward Validation Ledger](docs/STAGE_7.md) | Pronósticos prospectivos encadenados y reconciliables |
| 8 | [Research Operations](docs/STAGE_8.md) | Ciclo observable, idempotente y bloqueante ante datos deficientes |
| 9 | [Shadow Portfolio](docs/STAGE_9.md) | Cuenta nocional causal y replay contable sin bróker |
| 10 | [Decision Journal](docs/STAGE_10.md) | Calibración temporal de hipótesis humanas |
| 11 | [Research Work Queue](docs/STAGE_11.md) | Cola deduplicada de propuestas, separada de ejecución |
| 12 | [Local Research Draft Worker](docs/STAGE_12.md) | Borradores Ollama citados sobre evidencia sellada |
| 13 | [Human Draft Review Bench](docs/STAGE_13.md) | Utilidad, exactitud, citas y tiempo ahorrado medidos por personas |
| 14 | [Evidence Relevance Gate](docs/STAGE_14.md) | Bloqueo determinista de evidencia insuficiente antes del modelo |
| 15 | [Evidence-Aware Batch Planner](docs/STAGE_15.md) | Priorización y diversidad antes de gastar inferencia local |
| 16 | [Cierre de Quant Lab](docs/STAGE_16.md) | Cohorte histórica, optimización robusta e impacto de mercado |
| 17 | [Grafo temporal mundial](docs/STAGE_17.md) | Entidades, relaciones y eventos consultables point-in-time |
| 18 | [Propagación de exposición](docs/STAGE_18.md) | Caminos dirigidos, vigentes y explicables |
| 19 | [Cierre de World Intelligence](docs/STAGE_19.md) | Cuatro agentes especializados y pantalla mundial |
| 20 | [Fundaciones paper](docs/STAGE_20.md) | Sesiones, reconciliación independiente, límites y promoción bloqueada |
| 21 | [Identidad y continuidad](docs/STAGE_21.md) | Roles ligados al SO y detección fail-closed de sesiones omitidas |

### La compuerta actual de Fase 4

Antes de siquiera diseñar un piloto real, Atlas exige simultáneamente:

- 63 sesiones prospectivas elegibles por cada pronóstico maduro;
- 3 pronósticos maduros;
- 3 evaluaciones forward completas con al menos 21 sesiones;
- 84 días calendario reales desde el inicio de la evidencia;
- captura completa y a tiempo de todas las sesiones esperadas;
- cero discrepancias contables y cero límites duros violados;
- `owner` y `risk_officer` ligados a dos identidades distintas del sistema operativo;
- aprobaciones humanas vigentes sobre el fingerprint exacto de la evidencia.

Cumplir todos los requisitos no activa trading. Solo permite declarar
`review_ready_execution_disabled` y abrir una decisión humana separada sobre la siguiente fase.

### Horizonte estratégico posterior

Las fases futuras son una dirección, no una promesa ni autorización:

1. **Fase 5 — piloto mínimo reversible.** Empezaría en sandbox/paper del bróker, añadiría un modelo
   explícito de órdenes y estados, reconciliación externa, límites de capital y pérdida extremadamente
   bajos, doble aprobación, kill switch ensayado y procedimiento de incidentes. Cualquier uso de
   dinero real sería otra decisión consciente.
2. **Fase 6 — Portfolio Intelligence OS.** Unificaría múltiples estrategias y clases de activo,
   atribución, escenarios macro, liquidez, correlaciones cambiantes, presupuestos de riesgo y
   asignación de capital. La promoción seguiría basada en evidencia y capacidad.
3. **Fase 7 — fábrica de investigación.** Vigilaría nuevas fuentes, papers y repositorios; evaluaría
   licencia, seguridad, mantenimiento y valor incremental; propondría experimentos y mediría si los
   agentes realmente ahorran tiempo o elevan calidad.
4. **Fase 8 — escala selectiva.** Separaría workers, almacenamiento y orquestación solo cuando la
   laptop sea un límite medido. Añadiría colaboración, permisos, lineage operativo y recuperación,
   preservando una ruta local y un plan de salida para cada servicio.

La [hoja de ruta canónica](docs/ROADMAP.md) mantiene los compromisos ejecutables actuales. Ninguna
fase futura sustituye la obligación de demostrar valor neto fuera de muestra y seguridad operativa.

## Puesta en marcha

### Requisitos

- Windows 10/11 y PowerShell para los scripts incluidos.
- Python 3.12.
- Node.js LTS con `pnpm` o `npm` para el frontend.
- Ollama es opcional y solo se usa para borradores locales.
- Una identificación SEC y un token Tiingo gratuito son necesarios para poblar datos reales.

### Instalación del núcleo

Desde la raíz del repositorio:

```powershell
.\scripts\setup.ps1 -Python python
.\scripts\run-demo.ps1
```

El setup crea `.venv`, instala las dependencias bloqueadas, revisa el entorno y ejecuta las pruebas.
El demo funciona sin internet con precios sintéticos explícitamente identificados.

Instalación manual equivalente:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m atlas_finance doctor
.\.venv\Scripts\python.exe -m pytest
```

### Datos empresariales y mercado

SEC exige identificar la aplicación y un correo de contacto. La variable vive únicamente en la
terminal actual:

```powershell
$env:SEC_USER_AGENT = "Atlas Research nombre@dominio.com"
.\scripts\run-company.ps1 AAPL
.\scripts\run-financials.ps1 AAPL -AsOf 2026-08-21
.\scripts\run-research.ps1 AAPL -AsOf 2026-08-21
```

Para Tiingo, el prompt cifra el token localmente mediante Windows DPAPI y nunca lo imprime:

```powershell
.\scripts\set-tiingo-key.ps1
.\scripts\run-prices.ps1 AAPL
.\scripts\run-stage2-free-data.ps1
```

Después de poblar la caché, los flujos aceptan `-Offline`. Consulta los contratos de
[SEC](docs/SEC_DATA_CONTRACT.md), [mercado](docs/MARKET_DATA_CONTRACT.md),
[financials](docs/FINANCIAL_DATA_CONTRACT.md) y
[evidencia documental](docs/DOCUMENT_EVIDENCE_CONTRACT.md) antes de interpretar resultados.

### Aplicación de escritorio

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[desktop]"
.\scripts\build-desktop.ps1 -FrontendOnly
.\scripts\install-desktop.ps1
```

Crea el acceso directo **Atlas** en el Escritorio y el menú Inicio. La aplicación abre una
ventana propia sobre el runtime existente. Desde v0.24 dice si Atlas está trabajando o quieto y
lanza los ciclos (datos, quant, Fase 4, mundo) con un botón o con `run <trabajo>`; ver la
[etapa 24](docs/STAGE_24.md) y la [etapa 23](docs/STAGE_23.md).

### Terminal local en desarrollo

En una terminal:

```powershell
.\scripts\run-api.ps1
```

En otra:

```powershell
.\scripts\setup-frontend.ps1
.\scripts\run-frontend.ps1
```

Abre `http://127.0.0.1:5173/`. La interfaz consume `http://127.0.0.1:8765/api`, que escucha
exclusivamente en la laptop. Si la API no responde, cada panel muestra el error; no hay datos de
demostración.

Vistas principales:

- **Monitor:** watchlist con retornos, volatilidad, atraso de datos, lista de atención y tareas nocturnas.
- **Empresa:** precio, escenarios frente al cierre, ratios SEC por periodo y búsqueda en presentaciones.
- **Quant:** torneo por estrategia (en muestra, fuera de muestra, deflactado, costo alto), curvas y pronósticos sellados.
- **Laboratorio:** refutaciones de las estrategias vigentes, carteras candidatas con barrera deflactada, señales, riesgo y registro de experimentos.
- **Fase 4:** compuerta de promoción, diagnóstico y sesiones por pronóstico.
- **Mundo:** presión por entidad, eventos, comercio y propuestas de los agentes.
- **Trabajos:** catálogo lanzable, salida en vivo, historial y pendientes de investigación.

Consulta el [contrato de la API](docs/LOCAL_API_CONTRACT.md) y la
[guía del frontend](frontend/README.md).

## Flujos operativos

<details>
<summary><strong>Investigación diaria y delegación local</strong></summary>

```powershell
.\scripts\run-daily.ps1
.\scripts\run-stage8-research-ops.ps1
.\scripts\run-stage11-work-queue.ps1
.\scripts\run-stage14-evidence-preflight.ps1 -AsOf 2026-08-22
.\scripts\run-stage12-local-drafts.ps1
```

La cola solo propone. El preflight bloquea evidencia irrelevante sin llamar al modelo. Ollama solo
redacta un lote pequeño de borradores citados; una persona debe revisarlos explícitamente con
`run-draft-review.ps1`.

</details>

<details>
<summary><strong>Laboratorio cuantitativo</strong></summary>

```powershell
.\scripts\run-stage3-quant.ps1
.\scripts\run-stage4-tournament.ps1
.\scripts\run-stage5-capacity.ps1
.\scripts\run-stage6-evidence.ps1
.\scripts\run-stage7-forward-validation.ps1
.\scripts\run-stage9-shadow-portfolio.ps1
.\scripts\run-stage10-decision-journal.ps1
.\scripts\run-stage16-lifecycle-quant.ps1
```

Todas las estrategias comparten calendario, costos y contratos temporales. Ningún resultado elige
capital, AUM o promoción automáticamente.

</details>

<details>
<summary><strong>Inteligencia mundial</strong></summary>

```powershell
.\scripts\run-stage19-world.ps1
.\scripts\run-stage19-world.ps1 -Offline
```

World Bank, Wikidata, UN Comtrade y GDELT alimentan un grafo con procedencia y vigencia. Los eventos
CAMEO son reportes automatizados que requieren verificación humana.

</details>

<details>
<summary><strong>Operación paper controlada</strong></summary>

```powershell
.\scripts\run-phase4.ps1
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime operator-status
```

El ciclo registra únicamente evidencia futura elegible. Los instaladores de tareas programadas son
explícitos y no se ejecutan durante el setup. La programación paper no contiene credenciales de
bróker ni crea órdenes.

</details>

## Datos, privacidad y portabilidad

El código y el estado operativo se mantienen separados:

```text
Atlas\
├── src\                         # núcleo Python versionado
├── frontend\                    # terminal React/TypeScript
├── config\                      # políticas declarativas versionadas
├── docs\                        # contratos, etapas y ADR
├── tests\                       # pruebas deterministas
├── .venv\                       # entorno local; ignorado por Git
└── .atlas-runtime\              # datos, ledgers y artefactos; ignorado por Git
    ├── raw\                     # payloads originales y metadatos
    ├── data\atlas.duckdb       # almacén analítico local
    └── artifacts\              # informes, corridas y manifiestos
```

`.atlas-runtime` nunca debe subirse a GitHub. Credenciales, archivos `.env`, identificadores crudos
del sistema operativo y datos personales tampoco pertenecen al repositorio. Para mover únicamente
el estado mutable a otro disco:

```powershell
$env:ATLAS_HOME = "D:\AtlasData"
.\scripts\run-demo.ps1
```

La API no entrega secretos ni rutas absolutas, rechaza escrituras y solo acepta hosts loopback.

## Tecnología

| Capa | Base actual |
|---|---|
| Núcleo | Python 3.12 |
| Transformación | Polars |
| Consulta local | DuckDB |
| Interfaz | React 19, TypeScript y Vite |
| Modelos locales | Ollama, opcional y confinado a borradores |
| Automatización | PowerShell y Programador de tareas de Windows |
| Calidad | Pytest, Ruff y CI en Ubuntu/Windows |
| Datos gratuitos | SEC/EDGAR, Tiingo EOD, World Bank, Wikidata, UN Comtrade y GDELT |

Atlas evita desplegar de inicio bases vectoriales, orquestadores o plataformas ML pesadas. Un
componente externo solo se adopta mediante adaptador si supera una comparación reproducible de
valor, seguridad, licencia y costo operativo. Consulta el
[registro de componentes](docs/COMPONENT_REGISTRY.md).

## Métricas que importan

| Familia | Pregunta que debe responder Atlas |
|---|---|
| Integridad | ¿Cada cifra puede rastrearse hasta una fuente y un corte temporal? |
| Cobertura | ¿Qué datos faltan y qué conclusiones quedan bloqueadas por ello? |
| Evidencia | ¿El resultado se mantiene fuera de muestra y después de costos? |
| Robustez | ¿Sobrevive a parámetros, cohortes, liquidez y escenarios adversos? |
| Decisión | ¿Las probabilidades humanas están bien calibradas? |
| Agentes | ¿Los borradores ahorran tiempo sin degradar citas ni exactitud? |
| Operación | ¿Cada sesión fue capturada a tiempo y reconciliada sin diferencias? |
| Riesgo | ¿Los límites detienen el sistema antes de que una idea se convierta en daño? |

## Principios no negociables

- **Local primero:** la laptop es la plataforma inicial y la nube es una optimización futura.
- **Point-in-time:** publicación, observación, vigencia e ingesta son tiempos diferentes.
- **Procedencia completa:** cada transformación conserva una ruta de evidencia.
- **Fail closed:** ausencia, corrupción o ambigüedad bloquean; nunca se maquillan como éxito.
- **Separación de funciones:** agentes proponen, controles permiten y personas aprueban.
- **Complejidad ganada:** toda dependencia debe justificar memoria, costo y mantenimiento.
- **No autopromoción:** ningún modelo, estrategia o agente puede declararse listo por sí mismo.
- **Ejecución reversible:** cualquier futura ampliación empieza pequeña, observable y detenible.

## Verificación y contribuciones

Antes de proponer un cambio:

```powershell
.\.venv\Scripts\python.exe -m ruff check . --no-cache
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider
```

Reglas esenciales:

1. Las pruebas de la lógica central deben ser deterministas y no depender de internet.
2. Ningún cambio puede introducir fuga temporal o perder linaje.
3. Datos, secretos y artefactos generados permanecen fuera de Git.
4. Una integración externa requiere licencia revisada, propietario, versión, health check y salida.
5. Trading real solo puede discutirse mediante una tarea explícita y revisión humana separada.

## Guía de documentación

| Documento | Uso |
|---|---|
| [Roadmap](docs/ROADMAP.md) | Alcance aceptado y pendientes por fase |
| [Arquitectura](docs/ARCHITECTURE.md) | Capas, contratos e invariantes |
| [Seguridad](docs/SAFETY.md) | Fronteras entre investigación, propuesta, control y ejecución |
| [Etapa 21](docs/STAGE_21.md) | Identidad local y continuidad prospectiva |
| [API local](docs/LOCAL_API_CONTRACT.md) | Endpoints de solo lectura y límites |
| [Componentes](docs/COMPONENT_REGISTRY.md) | Qué se adopta, evalúa o descarta |
| [Historial de jornadas](docs/TODAY.md) | Definiciones de terminado de cada incremento |
| [ADR](docs/adr/) | Decisiones técnicas y criterios para evolucionar |

---

**Atlas busca elevar la calidad de las decisiones, no fabricar certeza donde no existe.**

Software de investigación experimental. Los resultados históricos y simulados no garantizan
resultados futuros.
