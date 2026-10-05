# ADR 0034 · Fuentes permitidas y versiones locales para renta fija

Estado: aceptado para implementar el plan del Hito 1 aprobado por el usuario.
Fecha: 4 de octubre de 2026.

## Problema

Las estadísticas económicas se revisan, sus portales fallan y la fecha de observación
no acredita cuándo Atlas pudo conocerlas. Publicar un número sin estos controles
confunde una estimación de curva, un precio negociado y una tasa de subasta.

## Decisión

Separar el nuevo almacén en `.atlas-runtime/fixed-income/fixed_income.duckdb`.
No usar ni migrar la base financiera heredada. Guardar originales por SHA-256 en
`raw/<hash>/source.bin`, fuera de Git; inserciones transaccionales en tablas de lotes,
observaciones, eventos y recibos. Nunca actualizar o eliminar un lote para corregirlo.
Conservar en cada lote el registro de fuente/permiso/origen vigente al importar.

La identidad de un lote incluye fuente, URL, versión de parser, original y registro
de fuente. Misma identidad no duplica observaciones; nueva revisión conserva la anterior.
Verificar originales, identidad y contenido normalizado antes de consultar/reproducir.
No reparar una discrepancia automáticamente. Un fallo deja recibo accionable.

`first_seen` usa el reloj real de consulta/importación en UTC. Fecha del dato y fecha
de publicación son campos diferentes; publicación desconocida permanece nula.
El histórico recibido ahora no se presume conocido antes. La consulta interna `known_at`
excluye versiones recibidas después; el corte `--as-of` de estado filtra fechas de datos
usando las versiones actuales y NO representa una reconstrucción point-in-time.

Registro de fuentes en `config/fixed_income_sources.json`; permiso y estado técnico
son independientes. Revisar origen real, no únicamente nombre del portal. Bloquear
fuentes restringidas, URLs ajenas y redirecciones no revisadas antes de consumirlas.
No sortear CAPTCHA ni interpretar páginas de error como datos.

TES: importar exportación CSV pública de Suameca, con sus tres series COP. Es una
estadística estimada por Banrep usando Nelson-Siegel y operaciones SEN/MEC como insumo;
no se reproducen cotizaciones individuales de esos sistemas. La reutilización pública
concreta se revisará antes de publicar. TPM admite CSV oficial y SDMX documentado.
DANE admite anexos oficiales del IPC total, con atribución obligatoria; no sustituir
índice total por un subíndice. Subastas y calendario IRC permanecen bloqueados mientras
no haya permiso aplicable acreditado.

Leer fechas de eventos explícitas del calendario oficial, conservando revisiones.
No inferir reuniones o publicaciones por recurrencias. No tratar ausencia en una
serie diaria TES como sesión omitida sin calendario oficial; reportar candidatos.
No rellenar con cero ni arrastrar el último valor.

El lector OOXML usa la biblioteca estándar, limita tamaños y extrae valores guardados:
no ejecuta fórmulas, macros ni enlaces externos. No añade una dependencia de Excel.

## Límites y consecuencias

La exportación manual TES es una dependencia operativa declarada; no se presenta como
actualización automática. Servicio SDMX puede fallar y se conserva esa evidencia.
La cobertura incompleta aparece en Inicio y no cambia estados de promoción.
Los límites numéricos son controles amplios de plausibilidad, no un modelo económico.
La frescura por antigüedad es una alerta; un calendario de publicación no acreditado
impide afirmar que una observación está vencida.

DuckDB local y hashes detectan corrupción accidental; no son un almacenamiento WORM
ni protegen contra un administrador que reescriba toda la base y sus huellas. El registro
público de pronósticos, su append por commit y las protecciones de historia pertenecen
al Hito 2; estas observaciones no se cuentan como pronósticos.

No recomendaciones, órdenes, brókers, custodia ni publicación automática.
Se mantiene el congelamiento y los flags de investigación.

Una nueva recepción activa el original recibido, incluso si sus bytes ya se conocían
(A→B→A). La selección vigente usa recibos oficiales exitosos; las consultas históricas
excluyen recibos posteriores al corte. `first_seen` nunca se retrasa artificialmente.
La reproducción offline es de solo lectura: no agrega recibos de consulta ni borra errores.
Eventos retirados del último calendario se marcan como ausentes de esa versión, conservando
su antecedente; no se infiere que hayan sido cancelados.

El índice total IPC se importa de su archivo oficial separado, tras comprobar identidad,
hoja `IndicesIPC` y base diciembre2018=100. No se deriva de variaciones redondeadas.
Los meses sin valores quedan ausentes. El calendario DANE usa fechas del enlace explícito
de IPC total en el calendario mensual; excluye IPC sin alimentos/regulados. Ese original
no incluye hora, así que no se añade por suposición. El estado mensual señala próxima
publicación registrada, sin certificar que el último dato satisfaga un plazo no acreditado.
Un fallo de cualquier componente de una familia deja un recibo final de error de la corrida:
el éxito del índice no puede ocultar un fallo de las variaciones. Los recibos de cada intento
se conservan; no se mutan los anteriores.
