# Atlas

### Monitor semanal de renta fija colombiana

![Version](https://img.shields.io/badge/version-0.27.1-35d0aa)
![Estado](https://img.shields.io/badge/estado-hito_0-f4c95d)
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

Corte: 4 de octubre de 2026. v0.27 incorpora Biblioteca; v0.27.1 aplica el reenfoque del Hito 0.

| Capacidad | Estado |
|---|---|
| Biblioteca local | 13 papers candidatos, 16 fichas de métodos y ocho PDFs en la instalación principal; evaluaciones integrales pendientes |
| Monitor TES | Pendiente: fuentes oficiales aún no verificadas ni series cargadas |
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

## Capturas

Las capturas del Hito 0 muestran el estado real: fuentes y monitor pendientes, sin datos de muestra.

![Inicio TES](docs/assets/hito0-monitor.png)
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

Roadmap activo: `docs/ROADMAP.md`. Cierre y evidencia: `docs/MILESTONE_0.md`.
Decisión del reenfoque: `docs/adr/0033-colombian-fixed-income-focus.md`.
Biblioteca: `docs/STAGE_27.md` y ADR 0032. El historial previo sigue en Git y sus documentos de etapa.
