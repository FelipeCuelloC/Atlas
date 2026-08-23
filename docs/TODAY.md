# Objetivo verificable · Jornada 1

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
