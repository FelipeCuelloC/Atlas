# Validación · Qué significa «robusto»

## Evaluación temporal

Se congelan preguntas, resoluciones y criterios antes del test. Se conserva la intención de cada
experimento, incluidos fallos. Split por tiempo y por episodios: entrenamiento, validación para
hiperparámetros/calibración y test no usado para elegir modelo. Las transformaciones y pesos
se ajustan solo dentro del entrenamiento.

Pronósticos de horizontes superpuestos comparten resultados: no se tratan como observaciones
independientes. Embargo/purga cubre la superposición de etiquetas; intervalos por bloques y por
episodio. Al evaluar 48 meses se necesita seguimiento suficiente; filas sin resultado se censuran
o permanecen pendientes, nunca se convierten en negativas. Un estudio de supervivencia declara
supuestos de censura y su ajuste. Revisiones de datos y disponibilidad de etiquetas respetan vintages.

Por evento/horizonte: Brier, log-loss, curvas de calibración, pendiente/intercepto de calibración,
skill respecto a tasa base, cobertura de intervalos y conteo de episodios independientes.
ROC/PR y falsas alarmas complementan esos resultados, sin sustituir calibración.
Un modelo que siempre dice 1% puede parecer bueno con eventos raros; debe compararse con la base.
Se explicita clipping numérico de log-loss y se reportan predicciones extremas erróneas.

Para distribuciones de retorno: CRPS/quantile loss, calibración de cuantiles, cobertura de colas
y pruebas por régimen. Para simulación: error Monte Carlo separado de incertidumbre de modelo.
Probar convergencia numérica no demuestra que el mundo siga la distribución simulada.

## Política de publicación propuesta

No se marca `available` por acertar un backtest. Se permite `research_only` con evidencia limitada
y se reserva publicación calibrada para un evento/horizonte que supere criterios prerregistrados.
Se propone: al menos tres bloques temporales test, skill Brier y log-loss sin deterioro frente a
la tasa base, estabilidad por régimen, intervalo por episodio compatible con mejora, y prueba
de sensibilidad sin errores de tiempo. Se exige revisión del informe por evento, no un umbral AUC global.

Como filtro conservador inicial se propone un mínimo de diez episodios positivos independientes
en entrenamiento más evaluación; no es suficiente ni garantiza calibración. Si la rareza impide
evaluación fiable, usar cota/escenario o `insufficient_evidence`, no llenar la muestra con réplicas.
Definir el mínimo final según potencia estadística y tamaño de mejora antes de ajustar modelos.
Nunca inventar independencia entre países afectados por una misma crisis.

48 meses se evalúa por separado y puede permanecer experimental aunque 12 meses pase.
La evidencia prospectiva empieza con emisiones reales futuras: replay histórico no la reemplaza.
No se condiciona la habilitación del motor paper ni la compuerta de trading a estos resultados.

## Pruebas deterministas obligatorias

1. Añadir una revisión publicada después del corte no cambia un pronóstico pasado.
2. Una publicación sin vintage verificable no entra retroactivamente al entrenamiento.
3. Datos/etiquetas desconocidos al corte no influyen en ajuste o selección del modelo.
4. Mismo input, versión y semilla producen la misma huella y emisión sin duplicar ledger.
5. Toda probabilidad es finita y entre 0 y 1; falta de datos produce null con reason_code.
6. Primera ocurrencia conserva P6 <= P12 <= P24 <= P48 y hazard válido.
7. Un modelo sin soporte de 48 meses devuelve unsupported_horizon sin extrapolar silenciosamente.
8. Un evento ya en curso no se presenta como un nuevo inicio futuro.
9. Ventana calendario y cierre/feriados de mercados se calculan con contratos distintos.
10. Un agregado parcial conserva peso no observado; países y regiones no se duplican.
11. Peso económico, calidad de evidencia y P(evento) no se convierten entre sí por multiplicación.
12. Duplicar titulares/rutas del mismo hecho no cambia el posterior por falsa independencia.
13. Ciclos temporales se desenrollan; ciclos instantáneos no soportados fallan con explicación.
14. P(Y|X) y escenarios forzados no se etiquetan como P(Y|do(X)) sin identificación válida.
15. Escenarios superpuestos no se suman como una partición exhaustiva.
16. USD 500 y USD 5.000 tienen probabilidades iguales y pérdidas escaladas en el caso sin costos fijos.
17. Costos fijos, unidades enteras, dividendos y FX rompen esa igualdad solo cuando corresponde.
18. Caída desde el aporte y drawdown desde el máximo se reportan por separado.
19. Un salto simulado recuperado antes del vencimiento cuenta en pérdida durante el camino,
    aunque no cuente en pérdida terminal.
20. Corrupción de hash, frescura vencida o dependencia inválida bloquean una emisión actual.
21. Labels retrasadas permanecen pendientes y las correcciones se añaden sin borrar el pasado.
22. Ningún endpoint GET crea archivos, altera roles o inicia trabajos.
23. El lenguaje explicativo no añade probabilidades, coeficientes o recomendaciones nuevas.
24. Mantener recommendation=null, investment_ready=false, live_trading=false y orders_sent=0.

## Definición de terminado para la primera entrega funcional

1. Cinco preguntas exactas y versionadas con resolución verificable y horizontes 6/12/24/48.
2. Datos y etiquetas con cortes temporales y revisión histórica demostrados por fixtures.
3. Baseline y modelo de eventos con calibración publicada o abstención por evento/horizonte.
4. Pesos y cobertura separados para actividad, transmisión y cartera, sin puntaje universal.
5. Consulta USD 500 que distingue pérdidas terminales y durante el camino, con costos declarados.
6. Explicación de escenarios con fuentes y distinción entre asociación e intervención causal.
7. Ledger/manifiestos idempotentes, estados accionables y replay offline.
8. Pruebas, Ruff, tipos/build y navegador limpios, sin modificar roles ni ejecución.
9. Integración revisada contra la versión final de Claude, con primer ciclo auditable en runtime aislado.

Esta es una definición propuesta de una entrega futura; no declara ninguno de esos criterios
implementado por la mera existencia de este paquete de diseño.
