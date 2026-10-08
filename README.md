# Atlas

### Monitor semanal de renta fija colombiana

![Version](https://img.shields.io/badge/version-0.28.0-35d0aa)
![Estado](https://img.shields.io/badge/estado-hito_1_cobertura_parcial-f4c95d)
![Trading real](https://img.shields.io/badge/trading_real-deshabilitado-e66b6b)

**Análisis educativo, no asesoría de inversión.** Atlas no recomienda comprar o vender,
no promete rendimientos, no contiene un bróker y no envía órdenes ni custodia dinero.

## Qué es ahora

Atlas construirá un monitor semanal de una página para seguir la curva de TES colombianos
y los datos macro que la mueven. Mantendrá pronósticos públicos, fechados y calificados,
con reglas de resolución registradas antes de observar el resultado.

El producto se evaluará por continuidad, calidad de fuentes, Brier, calibración y tiempo
humano por semana. Añadir funciones no sustituye resultados prospectivos.

## Dónde estamos

Corte: 4 de octubre de 2026. v0.27 incorpora Biblioteca; v0.28.0 aplica el reenfoque del Hito 0.
Hito 1 integrado y verificado, con subastas restringidas como vacío documentado.

| Capacidad | Estado |
|---|---|
| Biblioteca local | 13 papers candidatos, 16 fichas de métodos y ocho PDFs en la instalación principal; evaluaciones integrales pendientes |
| Monitor TES | Base del Hito 1: TES COP 1/5/10 años, tasa de política, IPC total/variaciones y calendarios Banrep/DANE; subastas restringidas |
| Pronósticos TES y Brier | Pendientes del Hito 2; cero resultados que atribuir al nuevo producto |
| Postmaker LinkedIn | Espacio preparado; exportación PNG pendiente del monitor real del Hito 2 |
| Archivo público | Pendiente del Hito 3; nada publicado en esta etapa |
| Investigación heredada | Código y datos conservados, fuera de la navegación principal |

Empresa, inteligencia mundial, red causal, Economic Brain y laboratorio automático quedan
congelados durante ocho semanas. El laboratorio no arranca al abrir Atlas. Los comandos y
trabajos afectados se bloquean antes de escribir. Quant y Fase 4 conservan su historial;
sus resultados no se presentan como evidencia del monitor TES.

Inicio del congelamiento: **4 de octubre de 2026**. Revisión prevista: **29 de noviembre de 2026**.
La configuración `config/project_focus.json` no se desbloquea por el paso del tiempo.
No se deben cambiar sus valores para evitar el congelamiento aprobado.

## Cómo abrirlo

En PowerShell, desde `C:\Users\felip\Desktop\Atlas`, con el entorno y frontend ya instalados:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance.desktop.app
```

También se conserva el acceso directo existente que utiliza Python firmado. La ventana
reutiliza `.atlas-runtime`; no crea otra instalación financiera ni inicia el laboratorio.
La instalación de desarrollo está descrita en `docs/DEVELOPMENT.md`.

## Actualizar y consultar los datos

```powershell
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime fixed-income-update
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime fixed-income-status
```

La actualización automática busca anexos IPC del año actual, índice total y calendarios Banrep/DANE,
y prueba el servicio SDMX documentado de política. Si falla una fuente conserva sus datos
anteriores, registra el error y sale con código 2. TES necesita exportación CSV oficial;
política admite esa misma alternativa. No se descargan subastas sin permiso acreditado.

Para importar exportaciones oficiales, crear un manifiesto **local, fuera de Git**:

```json
{"schema_version":1,"files":[{"source_id":"tes","source_url":"https://suameca.banrep.gov.co/estadisticas-economicas/informacionSerie/640001/deuda_publica_tasas_cero_cupon_tes/","format":"tes_csv","path":"tes.csv"}]}
```

El archivo se ubica junto al manifiesto; formatos adicionales: `policy_csv`, `ipc_xlsx`,
`ipc_index_xlsx`, `banrep_calendar_html` y `dane_calendar_html`, con URL oficial revisada
en `config/fixed_income_sources.json`.

```powershell
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime fixed-income-update --manifest C:\ruta\local\manifest.json
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime fixed-income-update --offline
```

La reproducción offline verifica los originales y recalcula sus valores sin consultas de
red ni nuevos recibos. Nunca convierte una reproducción local en consulta oficial reciente.
`fixed-income-status --as-of AAAA-MM-DD` filtra fechas económicas sobre versiones conocidas
ahora: **no** representa lo conocido históricamente ni permite validar un backtest temporal.
La pantalla consulta sin descargar. Datos nuevos viven en `.atlas-runtime/fixed-income/`,
en una DuckDB separada de los almacenes financieros heredados.

Evidencia: 28.223 observaciones únicas, con TES hasta 25-sep-2026 y alerta de atraso.
IPC total hasta agosto2026; calendario oficial confirma publicación el 7 de octubre.
Subastas restringidas y continuidad TES no acreditada: cobertura incompleta documentada.
Fuentes y derechos: `docs/SOURCES_FIXED_INCOME.md`; pruebas y corridas: `docs/MILESTONE_1.md`.

## Capturas

Captura de la consulta real del Hito 1 y espacio LinkedIn pendiente del Hito 2.

![Inicio TES](docs/assets/hito1-monitor.png)
![Espacio LinkedIn](docs/assets/hito0-postmaker.png)

## Cómo se usará

1. Verificar permisos, formato y disponibilidad de fuentes oficiales públicas.
2. Cargar datos con fuente, URL, consulta y fecha de observación; rechazar errores de calidad.
3. Registrar pronósticos binarios o categóricos con probabilidades y regla previa de resolución.
4. Generar el monitor y resolver/calificar los pronósticos vencidos.
5. Derivar una imagen PNG para LinkedIn del mismo monitor; el usuario la publica.
6. Conservar monitor, historial y registro calificado en GitHub Pages.

La imagen incluye fecha, fuentes y aviso educativo; no introduce conclusiones adicionales.
GitHub Pages será el archivo verificable y LinkedIn la vitrina. Atlas no publica en redes automáticamente.

## Datos y seguridad

Los PDFs, DuckDB, datos y ledgers privados permanecen fuera de Git. No se guardan credenciales
ni se usa una fuente con licencia sin autorización de uso. Si no hay datos permitidos para TES,
se documentará el vacío en lugar de sustituirlo por scraping o cifras estimadas sin avisar.

El futuro registro **público** de pronósticos será una excepción deliberada: solo entradas
educativas sin información privada, agregadas mediante commits; correcciones en nuevas entradas.
Su implementación y las protecciones del historial corresponden al Hito 2.

## Hitos y decisiones

Roadmap activo: `docs/ROADMAP.md`. Evidencia: `docs/MILESTONE_0.md` y `docs/MILESTONE_1.md`.
Decisión del reenfoque: `docs/adr/0033-colombian-fixed-income-focus.md`.
Biblioteca: `docs/STAGE_27.md` y ADR 0032. El historial previo sigue en Git y sus documentos de etapa.
