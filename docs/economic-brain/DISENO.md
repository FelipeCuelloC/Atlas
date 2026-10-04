# Diseño · Un cerebro económico probabilístico

## 1. Preguntas que debe resolver

- ¿Qué eventos económicos pueden ocurrir dentro de 6, 12, 24 y 48 meses?
- ¿Qué cambió esa estimación desde la última emisión, y con qué evidencia?
- ¿Cómo podría transmitirse un choque entre países, materias primas, sectores y activos?
- ¿Cuánto de mi cartera está expuesto y qué distribución de pérdidas resulta bajo esos supuestos?
- ¿Qué probabilidades demostraron utilidad frente a una línea base cuando venció su horizonte?

Cada respuesta distingue observación, pronóstico, asociación, escenario y efecto causal identificado.
La clasificación acompaña al resultado; una explicación plausible no demuestra causalidad.

## 2. Tres enfoques considerados

| Enfoque | Ventaja | Límite | Uso propuesto |
|---|---|---|---|
| Puntajes ponderados y semáforos | Simple, barato, explicable | No estima probabilidades calibradas ni interacciones conjuntas | Panel de diagnóstico de datos |
| Red probabilística temporal + modelos de eventos y retorno | Expone supuestos, desfases y dependencias; admite falta de evidencia | Requiere definiciones, datos históricos y revisión de estructura | Núcleo recomendado |
| Red neuronal de grafos de extremo a extremo | Puede captar relaciones no lineales en redes grandes | Datos escasos para crisis, cambio de régimen, interpretación y sobreajuste | Challenger futuro, sin reemplazar automáticamente el núcleo |

El aprendizaje profundo no se excluye; su incorporación se gana contra modelos sencillos en pruebas
con datos disponibles en el momento de cada pronóstico. No se selecciona por producir gráficos atractivos.

## 3. Arquitectura

```mermaid
flowchart TD
    A[Fuentes oficiales y mercado] --> B[Observaciones con publicación y vintage]
    B --> C[Calidad, corte temporal y cobertura]
    C --> D[Estado macro y pesos por propósito]
    C --> E[Modelos de eventos por horizonte]
    D --> F[Red probabilística temporal]
    E --> F
    F --> G[Trayectorias conjuntas de economía y mercado]
    G --> H[Distribución de riesgo de USD 500 o cartera]
    F --> I[Mapa explicable de transmisión]
    E --> J[Ledger de pronósticos y resolución]
    J --> K[Calibración y comparación fuera de muestra]
    K -. revisión de modelos .-> E
    H --> L[Terminal de lectura]
    I --> L
    J --> L
```

Capas independientes: adaptadores; almacén temporal; registro de eventos; estimadores;
red de dependencias; escenarios; riesgo de cartera; evaluación; API y terminal.
El estimador no lee widgets. El LLM no asigna probabilidades, coeficientes, resultados ni pesos.
Puede explicar una salida numérica validada, con citas y sin añadir números nuevos.

## 4. Economía global «weighted»

Se mantienen cuatro vistas de pesos, con fecha, unidad, universo y fuente:

- **Actividad:** PIB en paridad de poder adquisitivo para agregados de actividad mundial.
- **Finanzas:** PIB nominal a tipos de mercado, exposiciones bancarias y moneda de financiación.
- **Transmisión comercial:** cuotas bilaterales, productos críticos y tablas de insumo-producto.
- **Mi cartera:** pesos invertidos y exposición operativa/geográfica de los instrumentos.

No se mezclan países con agregados regionales que ya los contienen. Europa se representa por sus
miembros o por un agregado, nunca por ambos a la vez. Los pesos se fijan con datos conocidos al corte.
La cobertura inicial de 12 países de World Intelligence no se denomina «economía mundial completa».
Se conserva el peso del resto no observado; no se redistribuye silenciosamente sobre los países disponibles.

`sum(w_i * P(evento_i))` significa **fracción esperada del peso económico expuesta** a esos eventos.
No significa probabilidad de recesión mundial, ni de al menos una recesión, ni de pérdida de cartera.
Una probabilidad de contracción global necesita trayectorias conjuntas de crecimiento y una definición
explícita del agregado. Para publicar ese resultado se propone cobertura >=95% del peso del universo
global definido y un tratamiento validado del resto; con menor cobertura se publica «parcial» y no
una probabilidad global. El 95% es una política propuesta, no un umbral científico universal.

## 5. Qué es un evento

Un evento es una pregunta binaria o de tiempo de llegada con versión, entidad, umbral, ventana,
origen del pronóstico, fuente de resolución y reglas sobre revisiones y datos faltantes.
«Que se caiga la economía» se descompone en recesión, contracción global, estrés de crédito,
caída bursátil y pérdida real de poder adquisitivo. No se publica una probabilidad del concepto ambiguo.

Ejemplo: «¿Comenzará un nuevo episodio de recesión de EE.UU. dentro de 12 meses desde este corte,
según la cronología NBER trasladada a USREC, que excluye el mes del pico?».
La recesión actualmente en curso tiene un nowcast separado. Si el estado actual es incierto,
se marginaliza esa incertidumbre o se muestra el resultado condicionado a expansión.
No se sustituye esa definición por dos trimestres negativos de PIB sin crear otro evento.

NBER resuelve con demora; un pronóstico puede quedar pendiente después de su horizonte.
No se resuelve «no ocurrió» por la mera ausencia de anuncio. Las etiquetas adjudicadas después
pueden evaluar el pronóstico, pero no se introducen en sus variables ni en entrenamiento a un corte
anterior a que la etiqueta fuera conocida. Cada cambio de resolución añade una nueva versión.

## 6. Horizontes crecientes

Los puntos iniciales son 6, 12, 24 y 48 meses calendario, extendibles a 96 y más si pasan validación.
No se confunden con sesiones de mercado. Fin de mes se calcula con una regla documentada.

Para primera ocurrencia, el núcleo estima riesgos condicionales mensuales:

`hazard(k) = P(primera ocurrencia en mes k | no ocurrió antes, información al corte)`.

`P(ocurre dentro de H) = 1 - producto(1 - hazard(k)), k = 1..H`.

Los riesgos condicionales comparten origen y modelo; no son probabilidades marginales independientes.
Así P6 <= P12 <= P24 <= P48. Incertidumbre de estado, parámetros y escenarios se integra antes
de resumir la curva. El cálculo usa métodos numéricos estables cerca de 0 y 1.

Probabilidad de estar en recesión exactamente al mes 48, rentabilidad al mes 48 y probabilidad
de haber perdido dinero en algún momento son otras preguntas. Solo las de ocurrencia acumulada
deben ser monótonas. No se corrigen probabilidades publicadas con un simple máximo sin registrar
el método de reconciliación y volver a validar su calibración.

48 meses puede quedar `unsupported_horizon`: no se duplica la probabilidad de 24 meses ni se
extiende una tasa constante por defecto. La interfaz crece aunque algunos estimadores aún no.
No se extrapola «en algún momento de la vida» desde un modelo de horizonte finito.

## 7. Motor de probabilidad

Orden de modelos candidatos: tasa base histórica temporal; hazard/logística regularizada;
modelo macro con variables de tipos, empleo, actividad y crédito; mezcla de modelos validada.
La red dinámica entra después como extensión de dependencias, no como requisito para estimar
la primera pregunta de recesión. Los parámetros iniciales no proceden de puntuaciones de noticias.

Pesos de modelos se ajustan solo en entrenamiento/validación temporal, nunca con el test.
Mezclas probabilísticas usan pesos no negativos que suman uno y representan distribuciones válidas.
Datos faltantes, frescura y desacuerdo entre modelos se muestran aparte de P(evento): una fuente
poco confiable no reduce aritméticamente la probabilidad de un evento adverso.

Un prior humano se distingue de una probabilidad estimada y conserva autoría/revisión local.
Si no hay calibración suficiente, el resultado es `research_only` o una cota de escenario;
si faltan datos indispensables, `probability = null`. Cero nunca representa falta de datos.
Una crisis extremadamente rara puede permanecer indefinidamente como escenario sin probabilidad.

El modelo de curva de tipos del NY Fed es una referencia de investigación. Su objetivo de recesión
a doce meses no se reutiliza automáticamente para «comienza dentro de doce meses» o para 48 meses:
definición y horizonte tienen que coincidir antes de comparar o mezclar.

## 8. Red y efecto dominó

Nodos: países, actividad, inflación, curvas de tipos, crédito, liquidez, divisas, energía,
cadenas de suministro, sectores, empresas, índices y vehículos invertibles.
Las aristas contienen tipo, dirección, desfase, unidad, distribución de coeficientes, fuente,
muestra, vigencia, identificación y versión. Su peso económico no es automáticamente una CPT
ni una probabilidad de contagio. No se toma `propagation_weight` del grafo actual como probabilidad.

Una red dinámica desenrolla el tiempo: un ciclo económico de realimentación puede cruzar periodos,
pero la inferencia de un periodo no admite ciclos instantáneos sin un solucionador validado.
Se proponen presupuestos iniciales de 48 nodos macro, 3 padres por nodo y un máximo de 4 pasos
visibles por explicación. Redes más grandes requieren benchmark de tiempo, memoria y estabilidad.

Ejemplo de hipótesis: interrupción energética -> petróleo -> inflación -> reacción monetaria
-> condiciones de crédito -> crecimiento/beneficios -> mercado. Cada enlace puede variar por
régimen; una caída de demanda puede bajar petróleo aunque exista un choque de oferta.
Desfases y efectos no se fijan por intuición al publicarlos como estimaciones.

Los choques comparten causas latentes. No se suman rutas correlacionadas ni se multiplican
marginales como si fueran independientes. Cada trayectoria se genera conjuntamente y cada
incremento se aplica una vez. La trazabilidad conserva rutas sin sumarlas como «confianza».

Tres operaciones distintas:

1. **Asociación:** P(mercado cae | petróleo sube), con evidencia observacional.
2. **Escenario:** imponer un choque y simular bajo supuestos explícitos, sin afirmar causalidad.
3. **Intervención causal:** estimar efecto de cambiar una variable solo si existen identificación,
   supuestos revisados y diagnóstico de sensibilidad. En caso contrario, resultado no disponible.

Una red neuronal futura puede descubrir candidatos a relaciones; no certifica las flechas causales.

## 9. USD 500 en el S&P 500

El índice y un ETF invertible tienen costos, dividendos y restricciones diferentes. La consulta
debe fijar referencia total-return o vehículo, moneda, fecha, reinversión, impuestos, fricción,
contribuciones y disponibilidad de fracciones. Por defecto, benchmark nocional en USD; nunca orden.

La cantidad invertida escala las pérdidas monetarias, no cambia la probabilidad macro en un modelo
sin impacto de mercado. Cambiar USD 500 por USD 5.000 conserva probabilidades y multiplica resultados
monetarios por diez solo con costos proporcionales y sin restricciones de unidades.

Resultados por horizonte:

- probabilidad de rentabilidad neta terminal <0;
- probabilidad de perder al menos 10%, 20% y 40% desde el valor inicial durante el camino;
- distribución del drawdown desde el máximo, distinta de pérdida desde el aporte inicial;
- cuantiles del valor final, pérdida de cola esperada y probabilidad/tiempo de recuperación;
- pérdida real después de inflación y sensibilidad USD/COP, si se solicita y hay datos;
- mismos resultados condicionados a escenarios macro, con rango de supuestos.

USD 500 con retorno de -20% son USD 400 antes de costos: ejemplo aritmético, no pronóstico.
No se publica una «chance de perderlo todo» usando una distribución normal de retornos.
Instrumentos apalancados, ilíquidos o con contraparte requieren un modelo distinto.

La mezcla de escenarios debe ser exhaustiva, mutuamente excluyente o generada por una distribución
conjunta. Para una partición válida: P(pérdida)=sum_s P(s)*P(pérdida|s).
No se suman directamente escenarios superpuestos como recesión, inflación y guerra.
Retornos dependen también de valoraciones, primas de riesgo y expectativas ya incorporadas al precio.
Un índice puede caer sin recesión o subir durante ella; el modelo no impone equivalencia.

Las simulaciones usan distribuciones con colas, regímenes y dependencia temporal como candidatos;
se contrastan con bootstrap por bloques y un benchmark sencillo. Se conservan semillas, muestras,
costos, periodo, universo y error Monte Carlo. Más trayectorias reducen ruido de simulación,
no corrigen un modelo equivocado.

## 10. «Live» y explicación

Actualización por nueva evidencia verificable: mercado según disponibilidad/permiso, macro según
calendario de publicaciones, comercio/banca según su frecuencia real. Una estadística anual no
se vuelve actual al consultar una API cada minuto. No se exige intradía en el primer módulo.

Cada tarjeta muestra pregunta, corte, horizontes, incertidumbre, estado, antigüedad de entradas,
cobertura, próxima publicación conocida, modelos, fuentes y cambio frente a la emisión anterior.
El historial conserva la probabilidad anterior. Se separa cuánto cambió por datos, revisión,
modelo o definición del evento mediante replay controlado, sin repartir cambios por intuición.

Recesión, inflación, crédito y petróleo no se presentan como apuestas ejecutables. La similitud
con un mercado predictivo está en preguntas resolubles, actualización e historial verificable;
no se introduce precio de contrato, libro de órdenes ni compra/venta.

## 11. Robustez y alcance

Pronósticos escasos o falsos positivos se evalúan por episodio y cohorte, no por miles de titulares
duplicados. Cada noticia conserva evento subyacente y grupo de dependencia. Un aumento de
cobertura mediática no modifica por sí solo la probabilidad.

Modelos y aristas pasan revisión y validación temporal. Una fábrica puede proponer alternativas,
pero no alterar umbrales, fuentes de resolución o criterios de aprobación para mejorar su score.
Se muestran probabilidades, tasas base y límites; no recomendaciones de inversión.

Primero se construye un producto útil de cinco eventos y una exposición al S&P 500. La expansión
global, la red de transmisión y el aprendizaje de grafos se validan por entregas separadas.
`recommendation: null`, `investment_ready: false`, `live_trading: false`, órdenes cero.
