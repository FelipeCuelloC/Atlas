# Contrato de evidencia documental

## Propósito

Atlas convierte el último 10-K, 10-Q y 8-K disponible al corte `as_of` en fragmentos locales
citables. El texto sirve como evidencia para investigación; no es una instrucción para Atlas ni
puede modificar políticas, ejecutar herramientas o autorizar operaciones.

## Fuente y caché

- La URL del documento primario proviene del índice oficial de presentaciones SEC.
- Cada HTML original se conserva en `.atlas-runtime/raw/sec/documents`.
- La caché guarda URL, hora de observación y SHA-256, y verifica el hash antes del uso offline.
- Un URL distinto, ruta insegura, hash alterado, documento vacío o formato inesperado se rechaza.
- La selección excluye cualquier formulario presentado después de `as_of`.

## Extracción

El extractor local elimina `script`, estilos, cabeceras XBRL ocultas y elementos marcados como no
visibles. Conserva texto narrativo y tablas visibles, detecta encabezados `Item`/`Part` y crea
fragmentos con superposición controlada. Cada fragmento contiene:

- formulario, accession number, fechas y URL oficial;
- hash y hora de observación;
- sección, índice y posición de caracteres;
- texto fuente, etiqueta de evidencia y confianza.

Atlas no resume ni altera el fragmento al almacenarlo. Un archivo puede truncarse únicamente al
límite explícito de 600 fragmentos, y esa condición queda registrada.

## Paquete de investigación

`atlas research TICKER` produce `documents.csv`, `evidence.csv` y `source_index.csv`, además de los
estados, ratios, mercado, preguntas abiertas, manifiesto, reporte y borrador de tesis. El borrador
queda vacío y marcado `draft_needs_human_review`; Atlas no infiere una recomendación por el simple
hecho de que un texto mencione oportunidades o riesgos.

```powershell
.\scripts\run-research.ps1 AAPL -AsOf 2026-08-21
.\scripts\run-research.ps1 AAPL -AsOf 2026-08-21 -Offline
```

La primera ejecución requiere `SEC_USER_AGENT`. La segunda usa únicamente el almacén y la caché
verificada. Si faltan precios o familias documentales, el resultado queda `partial` y lo declara en
sus preguntas abiertas.
