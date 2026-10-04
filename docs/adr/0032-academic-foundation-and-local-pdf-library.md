# ADR 0032 · Fundamentos comunes y biblioteca PDF local

Estado: aceptado · 4 de octubre de 2026.

## Contexto

Los métodos de Atlas necesitan una procedencia académica revisable en todas las áreas.
Una bibliografía por pantalla pierde la relación entre afirmación, edición, implementación y
resultado. El reconocimiento de una publicación no acredita sus conclusiones en esta instalación.

## Decisión

Mantener dos registros declarativos: papers y métodos. Cada relación nombra una afirmación,
su papel (fundamento/límite/contradicción), versión y página cuando se verificaron. La evaluación
separa seis dimensiones; conserva estados desconocidos y propuestas del asistente. Los papers
retractados no admiten nuevas relaciones como fundamento vigente.

Guardar objetos PDF por SHA-256 y recibos inmutables por paper/versión dentro del runtime local.
La publicación exclusiva evita sobrescrituras; un lock entre procesos impide importaciones
concurrentes. El lock abandonado exige revisar su causa, sin limpieza automática silenciosa.
Leer no crea directorios. Resolver un documento comprueba confinamiento, tamaño y hash.

La API importa bytes exclusivamente mediante acción explícita, origen local permitido,
tipo PDF, longitud acotada y procedencia/base de acceso declaradas. No importa URLs ni abre
rutas arbitrarias solicitadas por HTTP. No se guardan PDFs en Git ni se redistribuyen.
Las etiquetas editoriales verificadas se asocian al hash, no a cualquier archivo del paper.

Usar Mozilla PDF.js `pdfjs-dist` 6.4.299, Apache-2.0, como dependencia del frontend:
worker, fuentes y mapas locales; carga diferida; sin scripts, XFA ni ejecución de anotaciones.
La interfaz proporciona texto seleccionable, páginas, zoom y descarga de la versión local.
Un error de lectura es visible; la comprobación de cabecera/EOF no sustituye al parser.

Organizar nueve pantallas por propósito mediante una navegación única, conservando las rutas
y atajos existentes. Economic Brain deja de estar embebido en Quant y obtiene pantalla propia.

## Consecuencias y alternativas

Se evita copiar un repositorio externo o depender de un visor remoto. PDF.js añade un worker
de aproximadamente 1,3 MB y un chunk diferido de aproximadamente 0,5 MB; no se carga al inicio.
Se verificaron licencia, procedencia oficial y auditoría de dependencias sin avisos conocidos
en esta fecha. Eso no demuestra ausencia de vulnerabilidades futuras. Requiere Node compatible
(se verificó con Node 24). La excepción puntual de antigüedad de pnpm cubre esta versión recién
publicada, sin ejecutar scripts nuevos de instalación.

Una carpeta externa de PDFs carece de vínculos verificables; extracción y entrenamiento
automáticos se posponen hasta disponer de evaluación y controles suficientes. Los métodos
actuales no se sustituyen, no se promueven y no se validan por añadir citas.
