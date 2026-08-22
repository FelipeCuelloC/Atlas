# Contrato de estados financieros normalizados

## Alcance actual

Atlas transforma hechos XBRL ya almacenados desde SEC Company Facts en una tabla larga y
auditable. La primera taxonomía cubre ingresos, resultado operativo, resultado neto, EPS diluido,
activos, pasivos, patrimonio, efectivo, flujo operativo, capex y acciones en circulación.

Este conjunto sirve para tendencias y para preparar investigación. Todavía no constituye un modelo
de tres estados completo ni habilita una valoración de grado decisorio: faltan, entre otros, utilidad
bruta, impuestos, deuda, D&A y capital de trabajo.

## Corte temporal

Cada ejecución exige `as_of`. Atlas solo considera hechos cuya `filed_date` sea menor o igual al
corte. Si una cifra comparativa fue modificada después, una investigación histórica no puede verla.
Entre varias presentaciones disponibles al corte para el mismo contexto económico, se conserva la
más reciente y el desacuerdo se registra en `Conflict_Log.csv`.

## Periodos y derivaciones

- Anual: formulario anual, periodo fiscal `FY` y duración entre 300 y 400 días.
- Trimestre reportado: duración de hasta 120 días en 10-Q, 10-Q/A o 6-K.
- Q2 o Q3 derivado: acumulado actual menos el acumulado anterior reconciliable.
- Q4 derivado: año reportado menos Q3 acumulado; como alternativa, año menos Q1, Q2 y Q3
  reportados directamente.
- Instantáneos: se conservan en la fecha de cierre declarada por el emisor.

Toda derivación lleva `evidence_label=derived_calculation`, fórmula, fuentes de entrada y prueba
aritmética. Atlas no inventa un trimestre cuando faltan insumos exactos. TTM permanecerá desactivado
hasta que existan cuatro trimestres reconciliados.

Cuando el emisor no publica el tag `Liabilities`, Atlas puede derivar pasivos totales mediante la
ecuación exacta `activos - patrimonio` para el mismo cierre y fuente. La fila queda marcada como
cálculo, conserva los dos `row_id` de entrada y añade la prueba `activos = pasivos + patrimonio`.
Las etiquetas XBRL alternativas se combinan por contexto en orden de preferencia; una etiqueta de
respaldo nunca sobrescribe el mismo contexto de una etiqueta primaria.

## Unidades y signos

- USD se expresa en millones (`$mm`).
- Acciones se expresan en millones (`mm shares`).
- EPS conserva `USD/share`.
- Capex se normaliza como salida de efectivo negativa, aunque el hecho fuente venga positivo.
- `source_value` conserva el valor reportado o la fórmula; `normalized_value` contiene la cifra
  escalada y con la convención de signo aplicada.

## Ventana de salida

La salida conserva, como máximo, los cinco años y ocho trimestres más recientes por métrica y tipo
de periodo disponibles al corte. Menor cobertura no se rellena: genera una bandera visible.

## Artefactos por ejecución

```text
Source_Index.csv
Normalized_Financials_Long.csv
Financial_Ratios.csv
Conflict_Log.csv
QA_Flags.csv
Validation_Checks.csv
summary.json
manifest.json
```

Cada fila normalizada enlaza un `source_id`, la ubicación SEC, el hash de la respuesta cruda, la
fecha de presentación y la hora observada. Las validaciones de procedencia y unicidad son
bloqueantes; cobertura incompleta, conflictos y alcance parcial permanecen como alertas abiertas.

`Financial_Ratios.csv` calcula de forma determinista márgenes operativo, neto y de flujo libre,
flujo de caja libre, crecimiento interanual, pasivos/activos, ROA, ROE y rotación de activos cuando
existen insumos compatibles. Cada ratio conserva fórmula, filas de entrada y fuentes; una división
por cero queda vacía y genera una alerta en vez de inventar un resultado.

## Uso

Primero se crea o actualiza el expediente SEC. Después se normaliza con corte explícito:

```powershell
.\scripts\run-company.ps1 AAPL
.\scripts\run-financials.ps1 AAPL -AsOf 2026-08-21
```

Las fuentes crudas y los artefactos viven en `.atlas-runtime`, fuera de Git. El comando no consulta
un bróker, no genera órdenes y no emite una recomendación de inversión.
