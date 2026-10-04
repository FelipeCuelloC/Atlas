# Etapa 27 · Atlas v0.27 · Base académica y Biblioteca

Corte: 4 de octubre de 2026. Alcance: investigación local.

## Definición de terminado

1. Mantener un catálogo académico con identidad, fuentes, criterios separados y límites explícitos.
2. Cubrir las ocho áreas de métodos de Atlas, distinguiendo fundamento, límite y contradicción.
3. Conservar PDFs y recibos locales inmutables por SHA-256; repetir una importación no duplica.
4. Exponer lectura sin escrituras e importación explícita con controles de origen, tamaño e integridad.
5. Leer PDFs offline dentro de la app, con texto seleccionable, navegación y enlace a versión/página.
6. Agrupar las nueve pantallas por propósito, conservando rutas, atajos y actividad visible.
7. Separar la edición del PDF de la publicación citada y conservar toda evaluación pendiente real.
8. Superar pruebas offline, Ruff, TypeScript, build y revisión independiente; documentar evidencia.
9. Ejecutar importaciones reales idempotentes y contrastar hashes de los datos financieros previos.

## Resultado

El catálogo inicial reúne 13 papers y 16 métodos para datos, empresas, Quant, laboratorio,
Mundo, Economic Brain, Fase 4 y operación. Se distinguen asociaciones que fundamentan,
limitan o contradicen; las pruebas numéricas no se confunden con replicación empírica.
El perfil registra reconocimiento, método, reproducibilidad, evidencia independiente,
robustez y aplicabilidad por separado, sin una nota que oculte fallos.

Ocho PDFs públicos de autores o instituciones fueron contrastados con portada y metadatos,
importados dos veces y vinculados por hash a páginas verificadas del resumen. Cinco papers
conservan PDF pendiente. Todas las evaluaciones integrales y revisiones editoriales continúan
pendientes. Las lecturas parciales del asistente no se registran como revisión humana.

Los archivos y recibos viven en `.atlas-runtime/library`, fuera de Git. Una nueva edición crea
otra versión; no reemplaza una anterior. La API verifica tamaño, ruta confinada e integridad.
Una corrupción genera un error; un PDF cifrado o ilegible requiere una copia accesible.
La importación exige origen local permitido, acción explícita y base de acceso declarada.
Acceso público no implica licencia de redistribución.

La navegación agrupa nueve pantallas: Inicio, Investigación, Conocimiento y Operación.
Conserva atajos anteriores; Biblioteca usa 8 y Economic Brain 9. Cada área ofrece sus fichas
de métodos. El lector se carga al abrir un documento, con recursos y worker locales.

## Verificación

La integración se cierra junto al Hito 0: 440 pruebas offline pasan, Ruff, TypeScript y build limpios. Biblioteca y lector PDF fueron comprobados en navegador, con texto seleccionable y cambio de página sin errores de consola. `docs/MILESTONE_0.md` conserva la evidencia y los límites de la revisión visual.
La revisión independiente detectó y corrigió preflight de cabeceras de importación, una carrera
del texto al cambiar de página y etiquetas editoriales que debían asociarse al hash del archivo.
Las pruebas centrales no necesitan red. La importación real de ocho PDFs fue idempotente.

## Fronteras

No se cambian estrategias, parámetros, pronósticos sellados, ledgers financieros, identidades
ni compuertas. Se mantienen `recommendation: null`, `investment_ready: false` y
`live_trading: false`. No existen bróker ni órdenes reales.

Economic Brain mantiene su abstención: no hay modelos macro calibrados ni probabilidades
en vivo. Añadir bibliografía no resuelve identificación causal, revisiones de datos o calibración.
Los controles de ingeniería no reciben citas económicas decorativas.

## Operación

`library-status` consulta la biblioteca sin crear directorios. `library-import --paper-id ID
--file ARCHIVO --source ORIGEN --rights-basis BASE` registra una copia declarada.
`serve --library-actions` habilita esta acción independiente de los cinco trabajos existentes.
La app de escritorio operativa la habilita; el servidor de lectura la mantiene apagada.

Decisión arquitectónica: `docs/adr/0032-academic-foundation-and-local-pdf-library.md`.
