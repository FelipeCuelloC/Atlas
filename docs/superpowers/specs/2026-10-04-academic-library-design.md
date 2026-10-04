# Atlas: base académica común y biblioteca local

Propuesta de arquitectura · 4 de octubre de 2026 · sobre Atlas v0.26.0.

Estado: documento para revisión. No implementado. La inspección del repositorio fue de solo lectura; no se modificaron la aplicación ni sus datos. La numeración v0.27 es provisional hasta comprobar que no exista otra etapa en desarrollo.

## Objetivo y alcance

Fundamentar todo Atlas: datos, análisis empresarial, valoración, Quant, laboratorio, riesgo, evidencia prospectiva, inteligencia mundial, Economic Brain y agentes. Cada método debe poder explicar qué afirma, de dónde proviene, bajo qué supuestos funciona y qué evidencia tiene en esta instalación.

La Biblioteca será parte de la app. Almacena PDFs locales, permite leerlos sin conexión y conecta páginas concretas con métodos, hipótesis y experimentos. El catálogo no equivale a una certificación de resultados.

Se mantienen todos los límites vigentes: investigación local; sin bróker, custodia ni órdenes; `recommendation: null`, `investment_ready: false`, `live_trading: false`. Ninguna incorporación bibliográfica modifica pronósticos sellados, estrategias activas, identidades ni compuertas de promoción.

## Alternativas consideradas

1. Carpeta de PDFs y bibliografía por pantalla. Es sencilla, pero las citas pueden quedar desconectadas de las fórmulas, versiones y validaciones.
2. **Registro académico común, biblioteca local y fichas de métodos. Recomendado.** Une documentos y comportamiento verificable, permite una migración gradual y encaja en el monolito modular existente.
3. Descubrimiento automático y entrenamiento desde papers. Añade extracción y evaluación difíciles de controlar antes de disponer de procedencia, permisos y pruebas. Se considera una ampliación posterior; sus propuestas seguirían requiriendo revisión.

## Criterios de selección

Distinguimos reconocimiento, calidad metodológica y aplicabilidad. Un paper famoso puede ser fundacional y no ser una buena herramienta predictiva para nuestros datos. Un paper reciente puede ser valioso sin tener muchas citas.

### Condiciones de admisión al catálogo

- Identidad verificable: título, autores, fecha, DOI o identificador institucional estable, fuente primaria y versión exacta.
- Tipo explícito: artículo publicado con revisión por pares, documento de trabajo, manuscrito de autor, revisión o estándar técnico. NBER y una universidad son fuentes valiosas, pero alojar un documento allí no demuestra revisión por pares.
- Relevancia concreta: método o pregunta de Atlas a la que aporta, junto con límites y una posible condición de refutación.
- Estado editorial consultado: correcciones, retractaciones o expresión de preocupación, con fuente y fecha de consulta. Ausencia de un aviso no demuestra ausencia de problemas; si no se pudo verificar, queda como desconocido.
- Disponibilidad separada de derechos: enlace público no implica permiso de redistribución. El catálogo puede conservar metadatos aunque falte un PDF descargable lícitamente.

Un trabajo retractado puede conservarse como antecedente crítico, con advertencia visible, pero no admite nuevas asociaciones como fundamento vigente. Una corrección exige revisar la afirmación afectada, sin borrar versiones anteriores.

### Perfil de evaluación, con justificación

Cada dimensión se registra como `pendiente`, `débil`, `adecuada` o `fuerte`, con referencias que permitan revisar la clasificación. No calculamos una nota promedio que pueda ocultar un defecto grave. Estos criterios son una política propuesta para Atlas, no una escala académica universal validada.

| Dimensión | Pregunta verificable |
|---|---|
| Reconocimiento | ¿Es un aporte fundacional o tiene uso académico independiente documentado? Si hay citas, ¿cuál es la fuente y fecha, y cómo influyen edad y disciplina? |
| Método | ¿Define supuestos, estimandos, incertidumbre y diseño? ¿Su conclusión es teórica, descriptiva, predictiva o causal? |
| Reproducibilidad | ¿Hay datos, código e instrucciones? Si son restringidos, ¿se documenta cómo acceder y qué no podemos reproducir? |
| Evidencia independiente | ¿Existen replicaciones, extensiones o resultados contrarios de otros equipos? No basta con trabajos de los mismos autores. |
| Robustez | ¿Examina subperiodos, especificaciones, muestras y sensibilidad? ¿Controla búsquedas múltiples cuando corresponde? |
| Aplicabilidad | ¿Coinciden país, activos, frecuencia, horizonte, régimen, disponibilidad temporal y costos con el uso propuesto en Atlas? |

Para papers teóricos evaluamos demostraciones y supuestos; no les exigimos un experimento empírico inexistente. Para afirmaciones causales exigimos identificación y sus restricciones. Para predicción exigimos evaluación fuera de muestra y referencias simples. Para protocolos y seguridad usamos además estándares técnicos; no inventamos una justificación económica para controles de ingeniería.

La política sigue el principio de DORA de evaluar el contenido del trabajo, evitando usar el prestigio de la revista como sustituto de calidad. La disponibilidad de datos y código se inspira en la política de la AEA. Crossmark es una fuente para consultar actualizaciones editoriales, sin asumir cobertura completa.

Fuentes: [DORA](https://sfdora.org/read/), [indicadores responsables de DORA](https://sfdora.org/resource/guidance-on-the-responsible-use-of-quantitative-indicators-in-research-assessment/), [política de datos y código de AEA](https://www.aeaweb.org/journals/data/data-code-policy), [Crossmark](https://www.crossref.org/documentation/crossmark/).

## Relación entre papers y métodos

La unidad de fundamentación es una afirmación o método concreto, no una pantalla completa. Una cita no permite decir que todo el módulo ha sido validado.

Relación: paper y versión → afirmación y páginas → método y supuestos → implementación y versión → prueba → experimento → resultado.

Cada asociación distingue si la referencia fundamenta, limita o contradice la afirmación. Las referencias compartidas por varias implementaciones no se cuentan como evidencia independiente. Las revisiones humanas solo se registran cuando una persona realmente las realiza; la evaluación del asistente se identifica como propuesta automática.

### Estados separados

- Documento: candidato, catalogado, evaluado, corregido o retractado.
- PDF: disponible localmente, pendiente de permiso, no disponible o archivo rechazado, con motivo.
- Método: propuesto, implementado, verificado matemáticamente, replicado sobre datos del paper, evaluado fuera de muestra en Atlas, en seguimiento prospectivo.

Estos estados no forman una escalera automática. Un método teórico puede ser implementado y verificado sin replicación empírica; una implementación puede pasar pruebas numéricas y fallar fuera de muestra. Los resultados negativos permanecen visibles. «Prospectivo» no significa ventaja demostrada: se muestran muestra, horizonte, incertidumbre, costos y resultado frente a la referencia.

## Mapa inicial para todo Atlas

La tabla es una selección inicial para evaluar, no una declaración de replicación ni una lista cerrada de consenso. No se han comprobado individualmente derechos de todos sus PDFs ni todas sus actualizaciones editoriales.

| Área | Referencia inicial | Uso y límite en Atlas |
|---|---|---|
| Datos y disponibilidad temporal | Croushore y Stark, *A Real-Time Data Set for Macroeconomists* — trabajo de 1999 / artículo de 2001 | Motiva conservar versiones de datos disponibles en cada fecha. No valida por sí solo la ingesta actual. [Fuente institucional](https://www.philadelphiafed.org/surveys-and-data/real-time-data-research/real-time-data-set-for-macroeconomists). |
| Empresas y valoración | Ohlson (1995), *Earnings, Book Values, and Dividends in Equity Valuation* | Relación entre contabilidad y valoración bajo supuestos explícitos; mapear primero qué datos y ajustes faltan. No convertir ratios en precios objetivo certificados. [Identificador editorial](https://doi.org/10.1111/j.1911-3846.1995.tb00461.x). |
| Carteras y riesgo | Markowitz (1952), *Portfolio Selection* | Diversificación y covarianzas; documentar sensibilidad a parámetros y diferencia entre volatilidad y pérdida extrema. [Identificador editorial](https://doi.org/10.1111/j.1540-6261.1952.tb01525.x). |
| Quant y exposición a factores | Fama y French (1993), *Common Risk Factors in the Returns on Stocks and Bonds* | Referencia para separar exposición sistemática y rendimiento residual. Los factores del paper no son automáticamente las señales actuales de Atlas. [Editorial](https://www.sciencedirect.com/science/article/pii/0304405X93900235). |
| Laboratorio y selección de señales | Harvey, Liu y Zhu (2016), *… and the Cross-Section of Expected Returns* | Control de múltiples hipótesis y disciplina del presupuesto de búsqueda. No basta para calcular una probabilidad corregida sin historial comparable. [Documento de trabajo relacionado](https://www.nber.org/papers/w20592). |
| Estimadores y volatilidad | Bollerslev (1986), *Generalized Autoregressive Conditional Heteroskedasticity* | Contrastar fórmulas, restricciones y diagnósticos de GARCH con la implementación numpy/scipy existente. GARCH modela volatilidad condicional; no garantiza dirección del retorno. [Editorial](https://doi.org/10.1016/0304-4076%2886%2990063-1). |
| Pronósticos, journal y seguimiento paper | Gneiting y Raftery (2007), *Strictly Proper Scoring Rules, Prediction, and Estimation* | Evaluación de distribuciones y probabilidades, junto con calibración y resolución trazable. No convertir buenos scores en permiso de ejecución. [PDF de autor](https://sites.stat.washington.edu/people/raftery/Research/PDF/Gneiting2007jasa.pdf). |
| Mundo y cadenas de transmisión | Acemoglu, Carvalho, Ozdaglar y Tahbaz-Salehi (2012), *The Network Origins of Aggregate Fluctuations* | Fundamento para estudiar redes de producción y exposición. Un grafo de noticias no identifica los coeficientes de una red económica. [PDF institucional](https://economics.mit.edu/sites/default/files/publications/The%20Network%20Origins%20of%20Aggregate%20Fluctuations.pdf). |
| Economic Brain: crédito y actividad | Gilchrist y Zakrajšek (2012), *Credit Spreads and Business Cycle Fluctuations* | Hipótesis sobre información en spreads; replicación y disponibilidad de datos antes de una probabilidad de recesión. [Artículo](https://www.aeaweb.org/articles?id=10.1257/aer.102.4.1692). |
| Economic Brain: información macro | Stock y Watson (2002), *Forecasting Using Principal Components From a Large Number of Predictors* | Referencia para factores de muchas series, con corte temporal y comparación fuera de muestra. [PDF de autor](https://www.princeton.edu/~mwatson/papers/Stock_Watson_JASA_2002.pdf). |
| Valoración y transmisión a precios | Cochrane (2011), *Discount Rates* | Distinguir expectativas de flujos y tasas de descuento. La misma noticia puede tener efectos diferentes según esas vías. [Documento de trabajo relacionado](https://www.nber.org/papers/w16972). |
| Causalidad, agentes e interpretación | Angrist y Pischke (2010), *The Credibility Revolution in Empirical Economics*; Lucas (1976), *Econometric Policy Evaluation: A Critique* | Exigir identificación para lenguaje causal y advertir cambios de régimen. Los agentes deben citar y reconocer estos límites; las citas no validan al agente. [Angrist/Pischke](https://www.nber.org/system/files/working_papers/w15794/w15794.pdf), [Lucas](https://doi.org/10.1016/S0167-2231%2876%2980003-6). |

La selección se ampliará con referencias y críticas específicas para momentum, reversión, cointegración, costos e impacto de mercado, comparación de pronósticos, selección de universos y sesgo de supervivencia. Los métodos sin cobertura se mostrarán como pendientes, no como fundamentados mediante una cita tangencial.

### Primera auditoría de coherencia

El mapa debe registrar explícitamente: las diez empresas seleccionadas hoy no demuestran generalización; la señal de baja volatilidad necesita revisión por los resultados del laboratorio; los intentos conocidos no equivalen al historial completo de búsqueda; igual peso es una referencia evaluable, no una estrategia universalmente superior; el grafo mundial actual describe presión, no probabilidad; Economic Brain todavía carece de modelos macro validados.

## Biblioteca dentro de la aplicación

Nueva pestaña **Biblioteca**, accesible desde la navegación principal. Incluye búsqueda por título, autor, año, tema y método; filtros por tipo editorial, evaluación, disponibilidad del PDF y estado de la implementación.

La ficha presenta referencia completa, origen, versión, fecha de consulta editorial, permisos, resumen en español, supuestos, límites, evidencia contraria y enlaces a los métodos que la usan. El resumen se identifica como anotación de Atlas, separado del texto original.

El lector funciona dentro de Atlas y sin red: navegación por páginas, zoom y vínculo desde una cita hasta la página exacta. Distingue número de página del archivo y numeración impresa. Si hay un problema de lectura, explica el motivo y ofrece abrir el archivo local; esa alternativa no sustituye la verificación del lector integrado.

Importación inicial: archivo PDF elegido por el usuario o descarga explícita desde fuente editorial, repositorio institucional o sitio del autor. Los PDFs inaccesibles conservan su ficha y motivo. No se eluden restricciones de acceso ni se distribuyen copias sin permiso. Una descarga disponible para consulta privada no se trata como licencia para incluirla en Git o redistribuirla.

## Almacenamiento e integridad

Los metadatos curados, contratos y políticas pueden versionarse en Git si no contienen datos personales privados. PDFs, anotaciones privadas, historial de importaciones y datos derivados viven en una raíz local nueva, fuera de Git y separada de los ledgers financieros.

El archivo se identifica por SHA-256 de sus bytes. Reimportar exactamente el mismo archivo es idempotente. Otro archivo del mismo paper conserva una nueva versión; no sobrescribe el anterior. La identidad intelectual se relaciona por DOI o identificador institucional, sin fusionar solo por parecido del título.

Cada importación registra origen, fecha, hash, tamaño, versión declarada y disponibilidad de permisos. Los vínculos de cita incluyen identificador de versión, hash y página, de modo que reemplazar una edición no cambie una evidencia anterior.

La API entrega archivos por identificadores registrados, nunca por rutas arbitrarias aportadas por el navegador. Verifica que el archivo resuelto permanezca dentro de la raíz permitida. Importación con límite de tamaño y validación de formato; archivos dañados, cifrados sin acceso o no compatibles se rechazan o se conservan como no legibles con un error claro. Un texto extraído no puede dar instrucciones al sistema ni ejecutar contenido del documento.

El visor deberá servir todos sus recursos localmente, con vínculos externos sujetos a acción del usuario y sin JavaScript del PDF ni adjuntos ejecutables. Evaluar un visor mantenido, su licencia, vulnerabilidades y funcionamiento con el escritorio Windows antes de adoptarlo. No ampliar permisos globales de la app para resolver un fallo del visor.

## Desarrollo conjunto

La Biblioteca y las fichas establecen una única base para todos los módulos. Después, cada modificación sigue el mismo ciclo: pregunta → literatura y críticas → hipótesis medible → prueba matemática → réplica cuando corresponda → evaluación temporal fuera de muestra → seguimiento prospectivo.

Las prioridades de experimentación se ordenan por vacíos de evidencia y utilidad para Atlas; no por cantidad de papers añadidos. Los pesos de exposición económica se justifican con sus datos y mecanismos. La popularidad de un paper no se convierte en peso probabilístico.

La biblioteca puede fundamentar hoy la evaluación de riesgos de USD 500 en el S&P 500, pero publicar probabilidades a 6/12/24/48 meses seguirá requiriendo contratos de eventos, datos, modelo ajustado y calibración. Horizonte, pérdida terminal, pérdida durante el recorrido y recesión siguen siendo preguntas diferentes.

## Etapa propuesta: definición de terminado

1. Política de selección documentada y accesible en la app, con reconocimiento separado de método, reproducibilidad y aplicabilidad; retractaciones y estado editorial desconocido visibles.
2. Registro común con las referencias iniciales verificadas contra fuentes primarias, distinguiendo versiones publicadas y documentos de trabajo; toda ausencia de PDF o permiso tiene motivo explícito.
3. Inventario que cubra todas las áreas de Atlas y enlace métodos concretos con afirmaciones, supuestos, referencias y estado real de validación; los vacíos quedan visibles.
4. Pestaña Biblioteca con búsqueda y filtros, ficha en español y lector PDF integrado comprobado sin conexión dentro del escritorio Windows.
5. Importación local controlada, versiones por hash e idempotencia verificadas; PDFs y datos privados fuera de Git; sin sobrescritura de documentos ni modificación de ledgers financieros existentes.
6. Enlaces desde los módulos a sus fichas de método y desde las fichas a páginas exactas del PDF; referencias críticas y resultados negativos conservados.
7. Pruebas deterministas y sin red de deduplicación, versiones, vínculos, rutas inválidas, archivos no compatibles y errores de permisos; Ruff, TypeScript, build y verificación en navegador limpios.
8. README, ROADMAP, STAGE, TODAY y ADR actualizados; una importación real lícita repetida deja el mismo archivo y el mismo vínculo, con evidencia de integridad. Ningún paper catalogado se presenta como validación de inversión ni altera la compuerta paper.

Esta etapa entrega la base común y la biblioteca. La replicación completa de toda la literatura y la sustitución de todos los modelos requieren incrementos posteriores medibles; no se declaran terminadas por añadir PDFs.

## Revisión del documento

Se comprobaron alcance transversal, separación entre catálogo y validación, estados desconocidos, derechos distintos de disponibilidad, versiones sin sobrescritura, lectura offline y preservación de evidencia previa. La elección técnica del visor queda condicionada a una evaluación verificable de compatibilidad, licencia y seguridad durante la planificación; no hay dependencias instaladas ni productos nuevos en el repositorio.
