# Atlas v0.6 · Statistical Evidence Lab

## Objetivo

Evitar que el mejor resultado entre varias pruebas se confunda con una ventaja demostrada. v0.6
separa las cifras de toda la historia de la evidencia fuera de muestra, conserva el cohorte evaluado
en un contrato versionado y cuantifica incertidumbre y búsqueda múltiple. No selecciona una
estrategia, no declara significancia confirmatoria y no habilita inversión.

## Contrato de gobernanza

`config/quant_evidence.json` fija antes de cada nueva corrida:

- cohorte e identificadores exactos de las estrategias;
- estado de registro y exposición previa a resultados;
- métrica primaria y media nula;
- presupuesto total declarado de pruebas;
- semilla, bloques, repeticiones e intervalo del bootstrap;
- mínimo de observaciones fuera de muestra.

El cohorte actual es `retrospective_not_preregistered`: fue creado después de observar resultados
anteriores y declara `prior_exposure_to_results: true`. Atlas no permite cambiar esa etiqueta por
`prospective_locked` si el registro no precede la ventana de evaluación o si ya hubo exposición.
Su hash canónico entra al manifiesto.

## Evidencia estrictamente OOS

Atlas une únicamente los retornos diarios que caen en las ventanas de prueba de los folds
walk-forward purgados. Los periodos de entrenamiento, purga y embargo no entran al diagnóstico.
Por candidato informa:

- retorno geométrico, volatilidad y Sharpe anualizados OOS;
- intervalo de confianza por bootstrap circular de bloques;
- Probabilistic Sharpe Ratio frente a cero;
- probabilidad de Sharpe deflactado frente al máximo esperado por múltiples pruebas;
- fechas, folds y número de observaciones utilizadas.

El bloque de 21 sesiones conserva dependencia local mejor que un remuestreo diario independiente.
La semilla derivada por estrategia hace la corrida reproducible.

## Corrección conjunta

El Reality Check usa las fechas comunes de todos los candidatos, centra cada serie y remuestrea el
mismo índice por bloques para conservar la dependencia transversal. Compara el mayor retorno medio
observado contra la distribución nula del máximo. El resultado es un diagnóstico familiar: no
identifica un ganador y no corrige experimentos no declarados o ejecutados fuera de Atlas.

Aunque el umbral numérico se cruzara, `claim_allowed` permanece falso para este cohorte
retrospectivo. `statistical_significance_claim`, `automatic_selection` y `recommendation` son nulos.

## Artefactos nuevos

```text
evidence_contract.json
statistical_evidence.json
statistical_evidence_summary.csv
oos_returns.csv
```

Los cuatro se incluyen en el manifiesto y en la huella reproducible. La API publica los documentos
y las tablas mediante recursos permitidos. Quant Lab muestra la advertencia retrospectiva, la
prueba conjunta y los intervalos por estrategia.

## Ejecución

```powershell
.\scripts\run-stage6-evidence.ps1
```

Después de revisar ruta, hora y contrato, puede instalarse una tarea local con:

```powershell
.\scripts\install-stage6-task.ps1 -At '20:00'
```

La tarea solo lee datos almacenados y crea investigación. No usa credenciales de un bróker ni
envía órdenes.

## Definición de terminado

1. El cohorte y los supuestos estadísticos viven en un contrato versionado y validado.
2. El motor usa exclusivamente ventanas de prueba purgadas y conserva el fold de cada retorno.
3. Cambiar un retorno fuera de muestra no altera ningún diagnóstico.
4. El bootstrap por bloques es determinista y presenta intervalos, no certezas puntuales.
5. La corrección conjunta preserva fechas comunes y dependencia entre candidatos.
6. Un registro tardío no puede hacerse pasar por prospectivo.
7. Artefactos, API, reporte y Quant Lab muestran evidencia sin selección automática.
8. La corrida conserva `investment_ready: false` y `live_trading: false`.
9. Pruebas, Ruff, TypeScript, build y una corrida real finalizan correctamente.

## Límites abiertos

- El cohorte actual es retrospectivo y puede omitir intentos previos no documentados.
- El universo piloto todavía tiene supervivencia y delistings sin controlar.
- Un bootstrap histórico no demuestra estabilidad futura ni causalidad económica.
- Faltan un periodo de holdout prospectivo realmente sellado y paper trading reconciliado.

Ningún resultado de v0.6 es evidencia confirmatoria ni `investment_ready`.
