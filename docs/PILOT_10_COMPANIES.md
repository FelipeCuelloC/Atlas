# Piloto de diez compañías

El universo inicial evita bancos, aseguradoras financieras y REITs porque requieren normalizadores
sectoriales distintos. Busca variedad de industria, escala y calendario fiscal:

| Ticker | Rol en el piloto |
|---|---|
| AAPL | hardware, servicios y calendario fiscal semanal |
| MSFT | software, nube y cierre fiscal en junio |
| GOOGL | publicidad digital y nube |
| AMZN | comercio, nube y márgenes de negocios mixtos |
| META | publicidad y gasto intensivo en infraestructura |
| NVDA | semiconductores y crecimiento acelerado |
| COST | retail por membresía y calendario fiscal semanal |
| HD | retail cíclico y capital de trabajo |
| UNH | salud; requiere cautela sectorial, pero no taxonomía bancaria |
| CAT | industrial cíclica y exposición global |

## Criterios de aceptación por empresa

- expediente SEC válido;
- diez años de precios diarios con base de ajuste declarada;
- diez métricas financieras centrales con cinco años y ocho trimestres; acciones en circulación es
  una undécima métrica cuando SEC publica un total agregado fiable;
- ratios con insumos trazables;
- 10-K, 10-Q y 8-K citables;
- investigación `research_grade` y al menos una versión de tesis;
- valoración por escenarios, snapshot de monitoreo y seguimiento de hipótesis disponibles;
- ninguna violación temporal, fuente huérfana o entrada de ratio inexistente.

`atlas audit` mide estos requisitos y deja el estado `incomplete` mientras falte uno. El sistema no
convierte ausencia de datos en aprobación. La clave de mercado propia sigue siendo un prerrequisito
para completar la cobertura de precios del piloto.

Después de guardar el token gratuito con `scripts/set-tiingo-key.ps1`, el comando
`scripts/run-stage2-free-data.ps1` descarga y valida el universo completo, reconstruye las diez
investigaciones, actualiza el terminal y ejecuta la auditoría en una sola operación.
