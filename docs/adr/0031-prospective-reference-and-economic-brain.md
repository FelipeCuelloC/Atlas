# ADR 0031 · Comparación prospectiva aislada y Economic Brain

Fecha: 2026-10-03. Estado: aceptado para v0.26.

## Contexto

El laboratorio v0.25 cuenta 320 carteras probadas y no demuestra ventaja de las estrategias
vigentes sobre igual peso. Quant utiliza otro presupuesto de ocho intentos; sus porcentajes
no permiten afirmar confianza tras explorar la familia más grande. Además, emitir una
comparación histórica como si hubiese estado sellada entonces fabricaría evidencia.

El usuario prioriza la referencia prospectiva y coherencia de Quant, y después Economic Brain
con horizontes crecientes de 6, 12, 24 y 48 meses.

## Decisión

1. Mantener los contratos forward y la estrategia principal. Añadir un ledger propio de
   comparación con pesos de ambos lados, fuente verificable, sello actual y costos comunes.
   Solo sesiones capturadas a tiempo tras el sello; la entrada no suma madurez. Evaluar todos
   los pares activos y reportar errores por par. No usar este ledger para promoción.
2. Mostrar la referencia histórica desde los archivos existentes, en la ventana común del
   torneo. Preservar los archivos originales y el carácter retrospectivo del universo.
3. Proyectar el presupuesto declarado de Quant más las especificaciones distintas intentadas
   de carteras del ledger de Laboratorio. Intención, fallo o abandono cuentan; repetir el mismo
   experimento con datos nuevos no inventa una especificación nueva. La suma es un límite
   inferior; no reconstruye búsqueda externa ni correlaciones entre experimentos.
4. Abstenerse de una probabilidad de Sharpe corregida de toda la búsqueda mientras no haya
   retornos comparables de esa familia. Guardar el valor histórico bajo un nombre explícito
   de cohorte sellada, sin reescribir su artefacto. No fingir que multiplicar el presupuesto
   resuelve la corrección conjunta o la comparación con igual peso.
5. Separar la matemática de Economic Brain de la provisión de datos y de un modelo ajustado.
   Hazards condicionales para primera ocurrencia, pesos con cobertura visible y escenarios
   mutuamente excluyentes/exhaustivos. La exposición ponderada no es probabilidad global;
   la probabilidad macro no es la de perder dinero en una cartera.
6. Inicialmente, todos los eventos actuales tienen probabilidad nula y motivo accionable.
   El panel informa qué se ha instalado y qué falta. No entrenar una red causal con scores
   de presión existentes ni presentar correlaciones como intervenciones identificadas.

## Consecuencias y límites

No se reinstalan dependencias ni se adopta software externo. NumPy/SciPy/Polars existentes
siguen siendo suficientes; Smart App Control continúa intacto.
La referencia buy-and-hold dentro del par difiere de un rebalanceo mensual retrospectivo,
y no suplanta una cuenta sombra principal. Cambios futuros a ese método requieren un nuevo
contrato; nunca una edición de pesos ya sellados.

Los porcentajes de eventos llegarán únicamente tras contratos de fuentes/licencias,
vintages verificadas y validación por horizonte. USREC resuelve meses desde el posterior
al pico hasta el valle; su publicación/revisión se conserva y una resolución pendiente
no se interpreta como negativa. Fuente oficial: [FRED USREC](https://fred.stlouisfed.org/series/USREC).

Sin recomendación, broker, órdenes, identidad automática ni modificación de la promoción.
