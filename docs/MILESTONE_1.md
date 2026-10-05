# Hito 1 · implementación con cobertura parcial

Fecha de comprobación: 4 de octubre de 2026. **Hito pendiente**, no cierre artificial.
Análisis educativo, no asesoría de inversión.

## Qué cambió

Registro de siete familias de fuentes y permisos; ingesta de exportaciones CSV oficiales,
SDMX documentado, anexos XLSX DANE y calendario público Banrep. Fuente restringida se rechaza
antes de descargar o importar. No nuevas dependencias; lector OOXML acotado de biblioteca estándar.

Originales por SHA-256, observaciones, eventos, versiones y recibos por adición en una
DuckDB separada. Calidad rechaza fechas futuras, duplicados/conflictos, valores y unidades
inválidos. No rellena ausencias ni cambia ledgers financieros. CLI de actualización,
manifiesto local, reproducción offline de solo lectura, consulta API y pantalla Monitor.

## Datos reales verificados

En la instalación aislada de revisión:

| Serie | Observaciones únicas | Cobertura | Último valor |
|---|---:|---|---:|
| TES COP 1 año | 5.773 | 02-ene-2003–25-sep-2026 | 12,42 % |
| TES COP 5 años | 5.773 | 02-ene-2003–25-sep-2026 | 12,90 % |
| TES COP 10 años | 5.773 | 02-ene-2003–25-sep-2026 | 13,06 % |
| Política monetaria | 10.460 | 13-feb-1998–04-oct-2026 | 12,25 % |
| IPC mensual | 80 | Ene–ago de 2017–2026 | 0,39 % agosto2026 |
| IPC anual | 80 | Ene–ago de 2017–2026 | 6,24 % agosto2026 |

Total 27.939 observaciones, 12 originales/versiones; 36 eventos Banrep en calendario.
Las variaciones IPC son muestras enero–agosto de cada año, no una serie mensual completa.
Se muestran 36 meses ausentes dentro del rango. TES presenta 419 ausencias candidatas por
serie sin calendario oficial acreditado; no equivalen a sesiones omitidas demostradas.
Política tiene un día sin dato en el rango. Ningún faltante se rellena.

Las curvas son estimaciones cero cupón de Banrep sobre insumos SEN/MEC, no cierres negociados
de bonos individuales. El TES más reciente tiene nueve días de antigüedad al corte local;
la alerta pide revisión, no declara un incumplimiento probado de publicación.

## Corridas y fallos

Importación real de cuatro archivos oficiales por manifiesto: exit 0. Actualización posterior
IPC descargó ocho anexos publicados del año, sin inventar rutas futuras. Servicios SDMX
HIST/LATEST devolvieron HTTP500 inicialmente y HIST HTTP404 en la corrida final. Calendario
tuvo una consulta válida y otra rechazó una redirección no revisada. Resultado del actualizador:
exit 2, estado parcial; se conservan datos previos y recibos de error.

Reproducción offline sobre doce lotes: exit 0, cero peticiones de red; misma cantidad de
observaciones/versiones, valores y hashes. No se agrega un recibo oficial exitoso.
Las primeras consultas son actuales: estos históricos no acreditan evidencia prospectiva.

## Pruebas y revisión

Pruebas deterministas de parsers, permisos, calidad, transacciones, procedencia, integridad,
revisiones temporales, CLI/API, calendarios e idempotencia. Revisión independiente encontró
dos defectos: selección A→B→A y recibos falsos en replay; se reprodujeron con pruebas fallidas
y se corrigieron. Suite final: **474 pruebas Python, todas aprobadas**. Ruff y formato
limpios; TypeScript y build limpios; **5 pruebas frontend aprobadas**. Navegador comprobado
con datos reales parciales, runtime vacío y desconexión visible sin inventar datos.
La verificación de instalación principal se registra tras su corrida, sin anticipar resultados.

## Pendientes y riesgos

- Índice IPC total nacional aún no disponible en los archivos comprobados; subíndices no lo reemplazan.
- Próxima publicación IPC vigente no acreditada. No se infiere fecha ni hora por recurrencia.
- Subastas y calendario MinHacienda/IRC bloqueados por permiso pendiente; ninguna descarga automática.
- Calendario oficial de sesiones TES pendiente; continuidad se limita a candidatos.
- Publicación LinkedIn/Pages necesita revisión del uso concreto de Banrep y atribución DANE.
- TES necesita exportación manual; SDMX y redirecciones pueden fallar. No se prueba todavía operación semanal <45 minutos.
- Hashes y DuckDB detectan corrupción accidental, no garantizan WORM contra un administrador.

Sin órdenes, recomendaciones ni nuevos modelos. Congelamiento intacto. Hito 2 (pronósticos,
Brier, monitor HTML/PDF y PNG LinkedIn) requiere su propio plan y aprobación.
