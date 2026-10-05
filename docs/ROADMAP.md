# Roadmap activo · Monitor de renta fija colombiana

Inicio aprobado: 4 de octubre de 2026. Ocho semanas de foco; revisión el 29 de noviembre.
Cada hito necesita evidencia y aprobación de su plan antes de escribir código.
Aviso obligatorio: **Análisis educativo, no asesoría de inversión.** Sin trading real.

Estado al 4-oct-2026: Hito 0 cerrado. Hito 1 implementado parcialmente, con datos reales,
pruebas y fuentes documentadas; aún pendiente por índice IPC total y calendario IPC vigente.
Subastas restringidas: vacío aceptado/documentado, no cargadas. No se declara cobertura completa.
Detalle: `docs/MILESTONE_1.md`. Hitos 2 y 3 siguen sin implementar ni publicar.

| Hito | Entrega | Evidencia necesaria |
|---|---|---|
| 0 · semana 1 | Cerrar v0.27, congelar módulos, README y ADR, espacio LinkedIn | Suite verde, revisión visual y cambios integrados |
| 1 · semana 2 | Fuentes TES, Banrep, DANE y subastas MinHacienda; ingesta y calendario oficial | Tabla disponible/licencia/no encontrada, datos con procedencia y pruebas de calidad |
| 2 · semana 3 | Pronósticos binarios/categóricos inmutables, Brier/calibración y monitor HTML/PDF de una página; PNG para LinkedIn derivado del monitor | Monitor privado con datos reales, PNG correspondiente y pruebas de puntuación |
| 3 · semana 4 | GitHub Pages y monitor #1 con tres pronósticos; pieza para LinkedIn | URL pública, monitor publicado y archivo verificable |
| 4–7 · semanas 5–8 | Un monitor semanal, resoluciones, puntuación y balance mensual | Ejecución con un comando, menos de 45 minutos humanos, horas reales y fallos registrados |
| 8 · fin de semana 8 | Continuar, ajustar o pausar | Informe de emitidos/resueltos, Brier, calibración, tiempo semanal y fuentes fallidas |

Economic Brain, red causal, laboratorio automático, inteligencia mundial e investigación
empresarial congelados. Código y pruebas conservados. No funciones nuevas en semanas 5–8,
solo correcciones y automatizaciones que reduzcan el tiempo semanal.

LinkedIn es la vitrina; GitHub Pages conserva el historial. La publicación en LinkedIn es humana.
Toda integración de fuentes exige verificar carácter público, términos y formato previamente.
La fecha de revisión no desactiva automáticamente el congelamiento.

---

## Roadmap histórico · conservado, no es la prioridad activa

# Hoja de ruta

## Fase 0 · Cimientos confiables

- [x] Almacén local, contratos de datos, control temporal, simulador mínimo y manifiestos.
- [x] Primera fuente real en modo lectura: SEC/EDGAR con caché, hashes y expediente HTML.
- [x] Fuentes reales de precios desacopladas; Tiingo EOD gratuito es el proveedor predeterminado.
- [x] CI en Windows y vigilancia automática de dependencias.
- [x] Escaneo de vulnerabilidades y secretos en CI.
- [x] Normalizador SEC inicial con corte temporal, cinco años, ocho trimestres y auditoría.

## Fase 1 · Analista aumentado

- [x] Perfil temporal por empresa: estados financieros, eventos, tesis, riesgos y evidencia.
- [x] Terminal local con búsqueda, comparaciones, alertas y explicación de cada cifra.
- [x] Registro de hipótesis y resultado posterior para medir la calidad de nuestras decisiones.

La especificación ejecutable de esta fase vive en `docs/STAGE_2.md` bajo el nombre de producto
"Atlas Analyst Workbench".

La Fase 1 está cerrada en alcance de analista local: toda tesis y conclusión continúa sujeta a
revisión humana.

## Fase 2 · Laboratorio cuantitativo

- [x] Línea base point-in-time con validación walk-forward/purgada, costos y sesgos documentados.
- [x] Contrato temporal de universo, filtro por intervalos y puerta explícita para snapshots
  retroproyectados.
- [x] Cohorte histórica verificable con identidades exactas, salidas, retornos terminales y
  snapshots de ajustes archivados por hash y hora de observación.
- [x] Torneo de estrategias con tracking versionado y monitoreo de degradación; MLflow/DVC se
  adoptan solo si superan el benchmark operativo de la línea base.
- [x] Gateway local de solo lectura para terminal, expedientes, experimentos, auditoría y
  automatización, desacoplado del frontend.
- [x] Primera cartera long-only con límites, referencias y pruebas de estrés reproducibles.
- [x] Primer factor fundamental point-in-time con disponibilidad y linaje SEC conservadores.
- [x] Primer diagnóstico causal de capacidad por ADV, escenarios de AUM y robustez de costos.
- [x] Evidencia estrictamente fuera de muestra, intervalos por bloques y control diagnóstico de
  múltiples pruebas con registro retrospectivo explícito.
- [x] Ledger prospectivo encadenado, idempotente y reconciliable con sesiones futuras.
- [x] Ciclo local de Research Operations con health checks, alertas, lock, heartbeat e historial
  idempotente.
- [x] Cartera sombra nocional con entrada causal, fricción explícita, ledger de eventos y replay
  contable; sin bróker ni órdenes.
- [x] Decision Journal temporal con probabilidades humanas, Brier/log-loss y exclusión explícita de
  resoluciones no trazables.
- [x] Cola local deduplicada de investigación con frontera explícita entre propuesta, delegación y
  ejecución.
- [x] Worker Ollama local con evidencia sellada, citas verificadas, presupuesto, ledger de intentos
  y revisión humana obligatoria.
- [x] Banco de revisión humana para medir utilidad, citas, relevancia, exactitud y tiempo ahorrado
  sin autoevaluación del modelo.
- [x] Compuerta determinista de relevancia y preflight sin modelo para bloquear paquetes
  insuficientes antes de consumir Ollama.
- [x] Planificador de lote que inspecciona toda la cola y diversifica por ticker y familia antes de
  gastar llamadas locales.
- [x] Optimización robusta fuera de muestra, impacto de mercado e intradía.

La especificación y las limitaciones abiertas viven en `docs/STAGE_3.md`.
El incremento v0.4 de torneo, fundamentales y vigilancia vive en `docs/STAGE_4.md`.
El incremento v0.5 de universo temporal y capacidad vive en `docs/STAGE_5.md`.
El incremento v0.6 de gobernanza y evidencia estadística vive en `docs/STAGE_6.md`.
El incremento v0.7 de validación prospectiva vive en `docs/STAGE_7.md`.
El incremento v0.8 de operación autónoma research-only vive en `docs/STAGE_8.md`.
El incremento v0.9 de cartera sombra vive en `docs/STAGE_9.md`.
El incremento v0.10 de scorekeeping humano vive en `docs/STAGE_10.md`.
El incremento v0.11 de cola propositiva vive en `docs/STAGE_11.md`.
El incremento v0.12 de borradores citados vive en `docs/STAGE_12.md`.
El incremento v0.13 de evaluación humana vive en `docs/STAGE_13.md`.
El incremento v0.14 de relevancia de evidencia vive en `docs/STAGE_14.md`.
El incremento v0.15 de planificación diversa vive en `docs/STAGE_15.md`.
El cierre v0.16 del laboratorio cuantitativo vive en `docs/STAGE_16.md`.

La Fase 2 está cerrada en alcance research-only. `research_ready` no significa
`investment_ready`: madurar evidencia prospectiva y paper trading pertenece a la Fase 4.

## Fase 3 · Inteligencia mundial

- [x] Grafo temporal de compañías, personas, activos, cadenas de suministro y eventos
  geopolíticos codificados.
- [x] Propagación de exposición con fuente, confianza y vigencia.
- [x] Agentes especializados que generan investigaciones y propuestas revisables.

El grafo v0.17 vive en `docs/STAGE_17.md`, la propagación v0.18 en `docs/STAGE_18.md` y el cierre
v0.19 en `docs/STAGE_19.md`. La Fase 3 está cerrada en alcance research-only: los eventos GDELT
siguen siendo reportes codificados que requieren verificación; las propuestas no son
recomendaciones y ninguna acción se ejecuta automáticamente.

## Fase 4 · Operación controlada

- [x] Motor paper continuo, causal y append-only con reconciliación independiente.
- [x] Interruptor de emergencia, límites duros y separación local de roles auditada.
- [x] Identidades sensibles ligadas al SID/UID del sistema operativo, sin almacenar el identificador
  original.
- [x] Continuidad fail-closed: sesiones omitidas, tardías o con cobertura parcial bloquean la
  operación paper y la promoción.
- [ ] Acumular 63 sesiones elegibles por pronóstico, 3 pronósticos maduros, 3 evaluaciones forward
  completas y al menos 84 días calendario reales.
- [ ] Solo tras evidencia sostenida: piloto real de tamaño mínimo con aprobación humana.

Las fundaciones v0.20 viven en `docs/STAGE_20.md`; identidad y continuidad v0.21, en
`docs/STAGE_21.md`; integridad y diagnóstico v0.22, en `docs/STAGE_22.md`.
La Fase 4 sigue en curso: el diagnóstico del 2 de octubre detecta huecos históricos y cobertura
incompleta por posición. Un registro del día de entrada no aporta madurez; el backfill se conserva
sin sustituir evidencia prospectiva. El owner está inscrito; falta la identidad independiente de
riesgo y las revisiones humanas. Cualquier implementación de bróker permanece fuera de alcance.

- [x] Diagnóstico CLI/API de solo lectura y panel actual en Operaciones.
- [x] Calendario NYSE 2026–2027 con sesiones cerradas, festivos y cobertura explícita.
- [x] Cuarentena firmada de pronósticos inválidos, sin reescribir el ledger ni relajar límites.
- [x] Un pronóstico por decisión, topes alineados a 40 % y verificación de coherencia.
- [x] Ciclo de vida de cuentas paper: cierre por madurez, vencimiento o retiro firmado.
- [x] Recapturas económicas verificadas, exclusión de entrada y append sin reemplazar bytes.
- [x] Frescura de evidencia contrastada con puntas de ledgers y huellas del mercado observado.

## Operación desde el terminal

- [x] v0.23: aplicación de escritorio sobre el runtime existente (`docs/STAGE_23.md`).
- [x] v0.24: terminal operable con actividad visible, trabajos lanzables y monitor en vivo
  (`docs/STAGE_24.md`).
- [x] v0.25: laboratorio econométrico, registro de experimentos y fábrica continua mientras la
  aplicación esté abierta (`docs/STAGE_25.md`).
- [x] v0.26: proyectar el presupuesto conocido Quant + Laboratorio, declarar corrección incompleta
  y registrar una comparación prospectiva contra igual peso (`docs/STAGE_26.md`).
- [ ] Reconstruir series OOS comparables de toda la búsqueda para una corrección conjunta válida.
- [x] Base de Economic Brain: contratos de eventos, horizontes 6/12/24/48 meses, matemática
  determinista y abstención explícita en Quant.
- [ ] Economic Brain: fuentes con vintages, modelos calibrados por horizonte, red temporal de
  efectos y escenarios conjuntos de cartera, sin transformar presión diagnóstica en probabilidad.
- [ ] Carril de código en ramas para revisión humana, apagado por defecto.
- [ ] Universo más amplio para regresiones de corte transversal.


## Fundamentos comunes y conocimiento local

- [x] v0.27: catálogo académico común, fichas de métodos y PDFs versionados locales.
- [x] Biblioteca integrada, referencias por versión/página y navegación por áreas.
- [ ] Completar revisión editorial, evaluación integral y evidencia independiente de cada paper.
- [ ] Replicar métodos con datos originales y medir su aplicabilidad en Atlas cuando corresponda.

La base bibliográfica no cierra Fase 4 ni produce probabilidades macro actuales.
