# Objetivo activo · Hito 1: datos oficiales y procedencia

Plan aprobado el 4 de octubre de 2026. Base implementada con cobertura incompleta
documentada: subastas restringidas. No se afirma que las cuatro familias estén cargadas.

Definición de terminado:

1. Registrar siete familias de fuentes, términos, formato y estado; bloquear fuentes restringidas.
2. Cargar TES COP 1/5/10 años, tasa de política e IPC nacional con formatos oficiales comprobados.
3. Conservar por observación fuente, URL, fecha económica, consulta, unidad y hash del original.
4. Preservar revisiones y consultas por adición, incluidas reversiones A→B→A; repetir no duplica datos.
5. Verificar originales y valores sin red y sin simular consultas oficiales nuevas.
6. Rechazar duplicados, conflictos, unidades/valores inválidos y futuro; mostrar cobertura y antigüedad.
7. Mostrar eventos explícitos y revisiones oficiales; fechas/horas desconocidas quedan pendientes.
8. Superar suite completa, Ruff, TypeScript, build, navegador y revisión; correr datos reales y verificar integridad previa.

Datos IPC total y fecha oficial de publicación ya acreditados. Pendientes: calendario
de sesiones TES, permiso de subastas y comprobación del uso público de Banrep.
No iniciar Hito 2 sin plan aprobado.
Detalle de cantidades, controles y errores: `docs/MILESTONE_1.md`.

---

# Hito 0 · cerrado

Definición de terminado:

1. Integrar v0.27 únicamente tras suite completa y verificación visual limpias.
2. Activar la bandera de congelamiento y ocultar los módulos afectados sin borrar código.
3. Evitar arranque automático y ejecuciones de módulos congelados antes de escribir datos.
4. Mostrar el foco TES y los pendientes reales; no simular un monitor disponible.
5. Preparar Postmaker LinkedIn, con generación real prevista junto al monitor del Hito 2.
6. Documentar alcance, comando de arranque, capturas, aviso educativo y ADR.
7. Conservar pruebas heredadas y verificar configuración activa e inválida.
8. Confirmar integridad de datos existentes y registrar commits de cierre.

Detalle y resultados: `docs/MILESTONE_0.md`.

---

## Historial previo

# Objetivo verificable · Jornada 1

## Etapa 27 · Atlas v0.27 · Base académica, Biblioteca y navegación

Definición de terminado:

1. Mantener un catálogo académico con identidad, fuentes, criterios separados y límites explícitos.
2. Cubrir las ocho áreas de métodos de Atlas, distinguiendo fundamento, límite y contradicción.
3. Conservar PDFs y recibos locales inmutables por SHA-256; repetir una importación no duplica.
4. Exponer lectura sin escrituras e importación explícita con controles de origen, tamaño e integridad.
5. Leer PDFs offline dentro de la app, con texto seleccionable, navegación y enlace a versión/página.
6. Agrupar las nueve pantallas por propósito, conservando rutas, atajos y actividad visible.
7. Separar la edición del PDF de la publicación citada y conservar toda evaluación pendiente real.
8. Superar pruebas offline, Ruff, TypeScript, build y revisión independiente; documentar evidencia.
9. Ejecutar importaciones reales idempotentes y contrastar hashes de los datos financieros previos.

Detalle en `docs/STAGE_27.md`. No cambia estrategias, evidencia prospectiva ni promoción.

## Etapa 26 · Atlas v0.26 · Referencia prospectiva y base de Economic Brain

Definición de terminado:

1. Preservar estrategia principal, pronósticos y ledgers históricos.
2. Mostrar igual peso como referencia del torneo en su ventana común.
3. Sellar una comparación nueva por decisión, con ambos pesos, fuentes y costos comunes.
4. Capturar sesiones futuras completas a tiempo; excluir entrada y rechazar backfill.
5. Continuar todos los pares activos e integrar trabajos y scripts nocturnos.
6. Publicar el presupuesto conocido Quant + Laboratorio y abstenerse de una corrección incompleta.
7. Instalar la base matemática y contratos de cinco eventos con horizontes 6/12/24/48 meses.
8. Superar pruebas offline, Ruff, TypeScript, build y navegador con revisión independiente.
9. Verificar dos corridas reales idempotentes y hashes de ledgers/base existentes.

Detalle en `docs/STAGE_26.md`. Economic Brain todavía no estima probabilidades actuales:
faltan fuentes temporales, modelos, validación y red causal. Fase 4 sigue en acumulación.

## Etapa 25 · Atlas v0.25 · Laboratorio y fábrica de investigación

Definición de terminado y hallazgos en `docs/STAGE_25.md`: 414 experimentos registrados, barrera
deflactada por intentos reales y proceso de fondo ligado a la ventana.

## Etapa 24 · Atlas v0.24 · Terminal operable

Definición de terminado y evidencia en `docs/STAGE_24.md`: el terminal dice si Atlas trabaja o
está quieto, lanza los cinco trabajos del catálogo, muestra su salida y no usa datos de
demostración.

## Etapa 23 · Atlas v0.23 · Aplicación de escritorio

Definición de terminado y evidencia en `docs/STAGE_23.md`: la API sirve el terminal, el
ejecutable reutiliza el runtime existente y hay una sola ventana por usuario.

## Etapa 22 · Atlas v0.22 · Integridad de operación paper

Definición de terminado:

1. Consultar mercado, cadenas, continuidad y bloqueos mediante un diagnóstico sin escrituras.
2. Contar solo sesiones posteriores a entrada, conservando los registros históricos excluidos.
3. Conservar la primera captura y auditar recapturas; rechazar cambios económicos.
4. Comprobar frescura y disponibilidad de retornos por posición.
5. Contrastar faltantes, tardías y cobertura parcial con sesiones cerradas del calendario NYSE 2026.
6. Bloquear evidencia antigua mediante puntas reales, hashes y huellas del mercado observado.
7. Exponer diagnóstico y acciones en CLI, API de lectura y Operaciones.
8. Superar pruebas offline, Ruff, TypeScript, build y navegador; actualizar documentación y ADR.
9. Ejecutar dos ciclos reales auditables sin duplicar ledgers ni ocultar huecos históricos.

El detalle y la evidencia de cierre viven en `docs/STAGE_22.md`.
Fuera de alcance: bróker, órdenes, custodia, inscripción de identidades, aprobaciones humanas
automáticas y reparación de historia. Fase 4 permanece abierta.

## Definición de terminado

Al cierre de esta jornada Atlas debe poder, con un único comando y sin internet:

1. Crear un conjunto determinista de precios sintéticos claramente rotulados.
2. Rechazar nulos, duplicados, precios imposibles y velas incoherentes.
3. Calcular momentum y retrasar la señal para impedir que use información futura.
4. Simular una cartera larga con rotación y costos de transacción.
5. Guardar datos, señales, resultados y metadatos en DuckDB dentro de la carpeta local ignorada.
6. Producir un informe HTML, archivos CSV y un manifiesto con hash del insumo.
7. Superar las pruebas automáticas en Windows con Python 3.12.

## Fuera de alcance hoy

- Predicciones con machine learning.
- Noticias, documentos SEC o datos de mercado en vivo.
- Agentes autónomos de inversión.
- Interfaz estilo Bloomberg completa.
- Docker, nube o infraestructura distribuida.
- Conexión a Interactive Brokers u otro bróker.
- Trading real.

Dejar estas piezas fuera hoy no reduce la ambición: evita que un sistema grande crezca sobre datos,
evaluaciones o controles defectuosos.

## Jornada 2 · Primer analista empresarial

Definición de terminado:

1. Resolver un ticker estadounidense a su CIK oficial.
2. Obtener formularios recientes y hechos XBRL desde las API públicas de SEC.
3. Cumplir identificación y límites de acceso, con máximo tres solicitudes por expediente fresco.
4. Conservar cada respuesta original con hora de observación y SHA-256.
5. Normalizar perfil, formularios y métricas seleccionadas en DuckDB sin perder procedencia.
6. Generar un expediente HTML y archivos CSV con enlaces a formularios.
7. Poder repetir el flujo completamente offline desde la caché verificada.
8. Superar pruebas deterministas sin depender de internet.

Fuera de alcance: valoración, recomendación, consenso, precios, noticias, transcripciones y trading.

## Sesión larga · Atlas Research OS v0.4

Definición de terminado:

1. Registrar al menos tres candidatos con pesos versionados y sin selección automática de ganador.
2. Ejecutarlos bajo el mismo calendario, desfase, cartera, costos y folds purgados.
3. Reconstruir factores fundamentales SEC usando únicamente `filed_date < decision_date`.
4. Demostrar por prueba que una presentación del mismo día o una corrección posterior no altera el
   pasado.
5. Guardar comparación, métricas por fold, decisiones, curvas y linaje por estrategia.
6. Comparar corridas y alertar degradación de desempeño, rotación o cobertura.
7. Exponer torneo, salud y linaje en la API local y en Quant Lab.
8. Mantener `recommendation: null`, `investment_ready: false` y `live_trading: false`.
9. Superar pruebas, análisis estático, typecheck, build y verificación visual.

## Sesión larga · Atlas Research OS v0.5

Definición de terminado:

1. Versionar un contrato de universo separado de la watchlist operativa.
2. Filtrar entradas y salidas por intervalos efectivos sin usar membresía futura.
3. Impedir que el snapshot actual declare falsamente control de supervivencia.
4. Medir capacidad con ADV disponible hasta la decisión y tres escenarios de AUM.
5. Demostrar que modificar volumen futuro no altera cálculos pasados.
6. Repetir todos los candidatos bajo una cuadrícula común de costos.
7. Publicar universo, capacidad y robustez en artefactos, API y Quant Lab.
8. Mantener nulas la recomendación, la selección automática y el AUM automático.
9. Superar pruebas, análisis estático, typecheck, build y una corrida real auditable.

## Sesión larga · Atlas Research OS v0.6

Definición de terminado:

1. Versionar un cohorte estadístico y revelar exposición previa a resultados.
2. Rechazar cualquier registro prospectivo creado después del inicio de evaluación.
3. Extraer retornos únicamente de ventanas test walk-forward purgadas.
4. Probar que alterar observaciones fuera de test no cambia la evidencia.
5. Crear intervalos reproducibles mediante bootstrap circular de bloques.
6. Ajustar el Sharpe por el presupuesto declarado de pruebas.
7. Ejecutar una corrección conjunta sobre fechas comunes sin elegir ganador.
8. Publicar contrato, retornos OOS y diagnósticos en artefactos, API y Quant Lab.
9. Mantener nulas significancia confirmatoria, selección y recomendación.
10. Superar pruebas, Ruff, TypeScript, build y una corrida real auditable.

## Sesión larga · Atlas Research OS v0.7

Definición de terminado:

1. Sellar la cartera experimental vigente en un ledger local encadenado por hash.
2. Hacer idempotente una repetición exacta y rechazar reemplazos para la misma fecha.
3. Impedir que un replay histórico cree evidencia prospectiva.
4. Evaluar 21, 63 y 126 sesiones usando solo fechas posteriores a la emisión.
5. Descontar un costo de entrada explícito y conservar cobertura y fechas.
6. Publicar registro, progreso y resultados en artefactos, API y Quant Lab.
7. Mantener nulas promoción, recomendación y ejecución.
8. Superar pruebas, Ruff, TypeScript, build, navegador y dos corridas idempotentes.

## Sesión larga · Atlas Research OS v0.8

Definición de terminado:

1. Ejecutar un ciclo local con lock exclusivo y recuperación auditable de locks vencidos.
2. Medir almacén, mercado, espacio local, última corrida y ledger prospectivo.
3. Bloquear Quant Lab ante datos críticos o una cadena inválida.
4. Hacer idempotente una repetición con igual corte, configuración y datos.
5. Conservar resumen, salud, alertas, auditoría, manifiesto, heartbeat y ledger encadenado.
6. Exponer el ciclo y su historial mediante la API local de solo lectura.
7. Mostrar fuente real o demo explícita en la pantalla Operaciones.
8. Mantener ausentes órdenes, promoción automática y recomendaciones.
9. Superar pruebas, Ruff, TypeScript, build, navegador y dos corridas reales idempotentes.

## Sesión larga · Atlas Research OS v0.9

Definición de terminado:

1. Abrir una sola cuenta nocional por pronóstico prospectivo sellado.
2. Simular la entrada únicamente en la primera sesión común posterior a la emisión.
3. Aplicar comisión y slippage explícitos, sin cortos ni apalancamiento.
4. Conservar aperturas, fills y valoraciones en un ledger encadenado e idempotente.
5. Reconstruir por replay caja, unidades, NAV y retorno, y rechazar divergencias.
6. Exponer corridas y estado mediante API local y la pantalla Operaciones.
7. Mantener broker y credenciales ausentes, órdenes en cero y recomendación nula.
8. Superar pruebas, Ruff, TypeScript, build, navegador y dos corridas reales idempotentes.

## Sesión larga · Atlas Research OS v0.10

Definición de terminado:

1. Capturar una probabilidad humana opcional al crear una hipótesis medible.
2. Leer únicamente la última tesis visible al corte y rechazar evaluaciones futuras.
3. Resolver una condición incumplida en su fecha límite exacta.
4. Puntuar solo resultados binarios con probabilidad previa y evidencia identificada.
5. Calcular Brier, log-loss, hit rate y bins sin afirmar calibración con muestra insuficiente.
6. Sellar snapshots en un ledger encadenado, idempotente y no reemplazable en el mismo corte.
7. Publicar journal y auditoría mediante API y Evidence Explorer.
8. Mantener nulas conclusión automática, recomendación y ejecución.
9. Superar pruebas, Ruff, TypeScript, build, navegador y corrida real idempotente.

## Sesión larga · Atlas Research OS v0.11

Definición de terminado:

1. Recolectar únicamente alertas, tareas, preguntas, esperas y huecos visibles al corte.
2. Conservar ruta relativa y hash de cada fuente utilizada.
3. Deduplicar identidades estables y ordenar prioridades con un límite configurable.
4. Separar revisión humana, borrador citado candidato para Ollama y espera del sistema.
5. Sellar un snapshot por fecha en un ledger encadenado, idempotente y no reemplazable.
6. Publicar resumen, tareas, fuentes y auditoría mediante la API y Operaciones.
7. Mantener en cero ejecución, red, cambios de código, credenciales, broker y órdenes.
8. No instalar automáticamente la tarea programada ni invocar un worker local.
9. Superar pruebas, Ruff, TypeScript, build, navegador y corrida real idempotente.

## Sesión larga · Atlas Research OS v0.12

Definición de terminado:

1. Consumir únicamente propuestas `local_llm_cited_draft` desde una cola sellada.
2. Verificar ruta, ticker, corte y hashes del resumen y de la evidencia antes de delegar.
3. Limitar lote, fragmentos, caracteres, timeout y modelo mediante configuración estricta.
4. Aceptar solo JSON estructurado cuyas observaciones citen fragmentos suministrados.
5. Mantener cada salida pendiente de revisión sin aceptar ni completar la tarea.
6. Sellar intentos en un ledger encadenado, con replay idempotente y un solo reintento correctivo.
7. Publicar lotes y borradores mediante API de solo lectura y la pantalla Operaciones.
8. Mantener en cero red externa, cambios de código, credenciales, broker y órdenes.
9. Superar tests, Ruff, TypeScript, build, navegador y una corrida real con Ollama local.

## Sesión larga · Atlas Research OS v0.13

Definición de terminado:

1. Exigir una confirmación humana explícita para cada evaluación.
2. Verificar que resumen, borradores y auditoría originales conserven sus hashes.
3. Medir utilidad, citas, relevancia, exactitud factual y minutos ahorrados.
4. Impedir que `useful` o `rejected` oculten controles incompletos o contradictorios.
5. Sellar una sola revisión inmutable por borrador con replay idempotente.
6. Publicar métricas descriptivas y mantener nula cualquier afirmación de calidad.
7. Mostrar estado real vacío en API y Operaciones hasta que exista feedback humano.
8. No aceptar borradores, completar tareas, invocar modelos ni usar red, credenciales o broker.
9. Superar tests, Ruff, TypeScript, build y navegador sin fabricar una revisión real.

## Sesión larga · Atlas Research OS v0.14

Definición de terminado:

1. Sustituir coincidencias por subcadena por tokens exactos y normalización estable.
2. Impedir que `SEC` puntúe `security` o `cybersecurity`.
3. Exigir score y cobertura mínimos antes de cualquier llamada a Ollama.
4. Favorecer contexto de estados financieros para magnitudes financieras de forma explícita.
5. Crear un preflight idempotente que no consuma modelo, red ni intentos del worker.
6. Sellar ranking, cobertura, umbrales, auditoría y hashes en un artefacto local.
7. Publicar resultado e historial por API de solo lectura y mostrarlo en Operaciones.
8. Mantener en cero ejecución, credenciales, broker, órdenes y recomendaciones.
9. Validar con la cola real, tests, Ruff, TypeScript, build y navegador.

## Sesión larga · Atlas Research OS v0.15

Definición de terminado:

1. Inspeccionar todas las candidatas de la cola sin llamar al modelo.
2. Planificar únicamente paquetes que superen Evidence Gate.
3. Ordenar por prioridad, cobertura, score y posición estable.
4. Diversificar primero por ticker y familia de pregunta.
5. Hacer que worker y preflight compartan exactamente la misma selección.
6. Incluir el plan completo en el fingerprint del intento.
7. Exponer candidatas inspeccionadas, listas, planificadas, diferidas y bloqueadas.
8. No evadir el ledger de intentos ni ejecutar una tercera corrida Ollama.
9. Validar plan real, replay, manifiesto, API, frontend y navegador.

## Sesión larga · Atlas Research OS v0.16

Definición de terminado:

1. Fijar una cohorte histórica reproducible desde una fuente oficial archivada por hash.
2. Excluir símbolos ambiguos y cualquier ticker con ciclos históricos reciclados.
3. Verificar identidad, bolsa, fecha de cobertura y estado vigente o terminado por símbolo.
4. Exigir retorno terminal completo para cada intervalo cerrado y liquidarlo después del último
   retorno con costo explícito.
5. Archivar snapshots de ajustes con hora de observación y seleccionar vintages sin futuro.
6. Ejecutar optimización walk-forward con límites de activo, sector, liquidez y volatilidad.
7. Modelar spread, impacto no lineal y curva intradía declarada sin crear fills u órdenes.
8. Integrar ciclo de vida, optimización e impacto en auditoría, artefactos, API y Quant Lab.
9. Completar una corrida real con activos y salidas, y aprobar todos los controles bloqueantes.
10. Mantener `investment_ready: false`, recomendación nula, broker ausente y órdenes en cero.

## Sesión larga · Atlas Research OS v0.17

Definición de terminado:

1. Crear identidades estables para compañías, personas, valores, países, industrias y activos.
2. Separar tiempo de evento, publicación, observación y vigencia.
3. Integrar World Bank, Wikidata, UN Comtrade y GDELT sin servicios premium.
4. Conservar payload, URI, licencia, hora y SHA-256 y permitir replay offline.
5. Rechazar fuentes alteradas, relaciones huérfanas y conocimiento futuro.
6. Etiquetar GDELT como reporte CAMEO que requiere verificación humana.
7. Aprobar una corrida real con los tipos y fuentes obligatorios.
8. Mantener recomendación nula, broker ausente y órdenes en cero.

## Sesión larga · Atlas Research OS v0.18

Definición de terminado:

1. Propagar eventos únicamente por relaciones vigentes y en su dirección declarada.
2. Conservar el camino completo y las fuentes de cada exposición.
3. Bloquear ciclos y acotar profundidad, puntuación y cantidad de caminos.
4. Aplicar decaimiento temporal reproducible.
5. Evitar saturación por rutas correlacionadas mediante agregación conservadora.
6. Separar exposición adversa y de oportunidad.
7. Mostrar el resultado como presión diagnóstica, nunca como probabilidad o retorno esperado.
8. Aprobar pruebas y una corrida real con exposición explicable de compañías y valores.

## Sesión larga · Atlas Research OS v0.19

Definición de terminado:

1. Ejecutar cuatro agentes especializados sobre evidencia mundial sellada.
2. Limitar cada paquete y validar estructura y citas de cualquier borrador Ollama.
3. Conservar propuesta determinista aunque el modelo falle.
4. Exigir revisión humana y mantener aceptación y trabajo completado en cero.
5. Exponer corridas, tablas y agentes mediante API local de solo lectura.
6. Crear la pantalla World Intelligence con fuentes, vigencia, exposición, eventos y propuestas.
7. Aprobar tests, Ruff, TypeScript, build y verificación visual con datos reales.
8. Mantener red externa del agente, recomendación, broker, órdenes y trading en cero.

## Sesión larga · Atlas Research OS v0.20

Definición de terminado:

1. Convertir valuaciones sombra en sesiones prospectivas append-only.
2. Reconstruir cuentas con un reconciliador independiente.
3. Aplicar notional, concentración, pérdida, drawdown, frescura y kill switch.
4. Exigir madurez y dos aprobaciones ligadas al fingerprint exacto de evidencia.
5. Mantener promoción automática, bróker, credenciales, órdenes y trading deshabilitados.
6. Publicar el ciclo completo mediante API y Operaciones.

## Sesión larga · Atlas Research OS v0.21

Definición de terminado:

1. Ligar owner y riesgo a dos identidades distintas del sistema operativo.
2. No almacenar ni exponer SID, UID o nombre de cuenta original.
3. Verificar cadenas sombra y paper antes de evaluar continuidad.
4. Detectar valuaciones omitidas, tardías y coberturas parciales posteriores a la entrada.
5. Bloquear controles y promoción ante cualquier discontinuidad.
6. Impedir que el mismo snapshot de evidencia cree pronósticos duplicados en días distintos.
7. Exponer continuidad e inscripción saneada mediante CLI, API y Operaciones.
8. Aprobar pruebas, Ruff, TypeScript, build y una corrida real auditable.
9. Mantener bróker, ejecución automática y órdenes en cero.
