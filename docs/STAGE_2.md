# Etapa 2 · Atlas Analyst Workbench

## Objetivo

Convertir el expediente empresarial de Atlas en un flujo de investigación continuo. Al terminar,
`atlas research TICKER` combinará precios, estados financieros, documentos y memoria de tesis en
un informe trazable; `atlas daily` actualizará una lista vigilada y propondrá trabajo sin ejecutar
operaciones.

## Entregables

1. Precios EOD reales con fuente, hash, momento de observación, base de ajuste y política temporal.
2. Estados financieros normalizados para cinco años y ocho trimestres, con pruebas de periodos,
   unidades, reexpresiones y acumulados.
3. Documentos 10-K, 10-Q y 8-K convertidos en fragmentos citables sin perder el enlace oficial.
4. Motor analítico determinista para tendencias, calidad financiera y valoración por escenarios.
5. Tesis versionadas con evidencia a favor/en contra, falsificadores, catalizadores y revisión.
6. Ollama como trabajador de lectura y redacción; nunca como calculadora ni autoridad de control.
7. Terminal local con watchlist, empresa y tesis, más actualización diaria revisable.

## Contrato temporal

- `date` o `end_date`: periodo económico del dato.
- `filed_date` o fecha de mercado: momento del evento observado.
- `observed_at`: momento en que Atlas recibió la fuente.
- `availability_policy`: regla que determina cuándo un dato puede entrar en una decisión.
- `as_of`: corte explícito de cada investigación y simulación.

Una barra diaria usa `next_bar`: puede alimentar una señal únicamente en una observación posterior.
Un hecho SEC no puede usarse antes de su fecha de presentación y observación.

## Puertas de control

- Ningún cálculo crítico depende de texto generado por un modelo.
- Ninguna cifra sin fuente entra en valoración o tesis.
- Una fuente real nueva requiere ADR, caché verificable, prueba offline y revisión de condiciones.
- El sistema distingue precio bruto de precio ajustado; no los mezcla silenciosamente.
- Bancos, aseguradoras y REITs requieren normalizadores sectoriales antes de compararse.
- No existe conexión con bróker durante esta etapa.

## Secuencia de implementación

### 2A · Base operacional

- [x] CI en Windows, dependencias vigiladas y pruebas sin red.
- [x] Adaptadores EOD desacoplados; Tiingo gratuito como predeterminado y Alpha Vantage opcional.
- [x] Artefacto de actualización de mercado con manifiesto.

### 2B · Financials normalizados

- [x] Clasificación de hechos instantáneos, trimestrales, acumulados y anuales.
- [x] Cinco años y ocho trimestres; TTM sigue bloqueado hasta tener cuatro trimestres
  reconciliados.
- [x] Ratios con fórmula, periodo, unidad, evidencia y banderas de calidad.

### 2C · Investigación y evidencia

- [x] Extracción de secciones de formularios.
- [x] Índice local de fragmentos y enlaces fuente.
- [x] `atlas research` con resumen financiero y preguntas abiertas, sin rating automático.
- [x] Sensibilidad determinista por escenarios con supuestos e insumos trazables.
- [x] Alertas explicables por formularios nuevos y desviaciones materiales.

### 2D · Memoria y automatización

- [x] Watchlist piloto y tesis versionadas con falsificadores, catalizadores y evidencia.
- [x] Hipótesis humanas medibles con fecha límite, estado y evidencia de resultado.
- [x] `atlas daily` repetible y programable desde Windows.
- [x] Ollama recibe únicamente tareas acotadas y su salida queda marcada como borrador.

### 2E · Terminal y piloto

- [x] Panel local para watchlist, empresa y tesis.
- [ ] Poblar diez años ajustados del piloto cuando el usuario configure el token gratuito de Tiingo.
- [x] Auditoría automática de procedencia, tiempo, cobertura y fallos antes del laboratorio
  cuantitativo.

## Definición de terminado

- Diez años de precios diarios para el universo piloto, con acciones corporativas identificadas.
- Cinco años y ocho trimestres reconciliados por empresa.
- Toda cifra y afirmación material permite regresar a su fuente.
- Una investigación histórica no puede observar datos posteriores a `as_of`.
- Una nueva presentación o desviación material produce una alerta explicable.
- Las tesis conservan su historial y permiten medir qué hipótesis se cumplieron.
- El flujo diario puede repetirse desde caché y no envía órdenes.
