# ADR 0009 · Evidencia estadística retrospectiva antes de optimización

## Estado

Aceptado para Atlas v0.6.

## Contexto

El torneo compara cuatro estrategias sobre la misma historia. Reportar únicamente la mejor curva o
el Sharpe más alto ignoraría incertidumbre, autocorrelación y el hecho de haber mirado varios
candidatos. Adoptar ahora un optimizador o AutoML ampliaría esa deuda metodológica.

## Decisión

Atlas incorpora un módulo interno pequeño que:

1. extrae retornos solo de test walk-forward purgado;
2. aplica bootstrap circular por bloques con semilla versionada;
3. calcula Probabilistic y Deflated Sharpe como diagnósticos;
4. ejecuta una prueba conjunta del máximo sobre retornos centrados y fechas comunes;
5. obliga a declarar el cohorte retrospectivo y bloquea afirmaciones prospectivas tardías;
6. mantiene nulas la selección automática, recomendación y significancia confirmatoria.

No se incorpora una plataforma externa: el problema actual necesita pocas operaciones
deterministas, auditables y cubiertas por pruebas. MLflow o DVC seguirán siendo candidatos cuando el
volumen de experimentos haga medible su beneficio operativo.

## Consecuencias

Atlas reduce la falsa confianza y crea un formato para registrar futuros holdouts prospectivos. El
precio es más tiempo de corrida y más artefactos. Los resultados actuales siguen sin ser
confirmatorios porque el cohorte ya estuvo expuesto a la historia y el número real de pruebas
anteriores no puede reconstruirse con certeza.
