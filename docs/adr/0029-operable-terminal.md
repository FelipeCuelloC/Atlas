# ADR 0029 · Terminal operable

Fecha: 2026-10-03. Estado: aceptado para v0.24.

## Contexto

El terminal de v0.23 mostraba, pero no servía para trabajar:

- No decía si Atlas estaba haciendo algo o estaba quieto.
- No permitía pedirle nada: cada ciclo exigía una consola o esperar a la tarea nocturna.
- La ingesta diaria llevaba cuatro días sin terminar y ninguna pantalla lo decía. El script
  `run-daily.ps1` no propagaba el código de salida y `daily` devolvía 0 aunque no actualizara
  ningún precio, así que el Programador de tareas reportaba éxito.
- La interfaz caía a datos de demostración cuando un recurso fallaba, mezclando cifras inventadas
  con reales, y dedicaba buena parte de la pantalla a texto decorativo.

## Decisión

**Una ruta de escritura, con catálogo cerrado.** La API añade `POST /api/jobs/{job_id}/run`. El
cuerpo se ignora: la petición nombra un trabajo, nunca un comando. El catálogo vive en
`jobs.py` y contiene cinco trabajos (datos, quant, Fase 4, ciclo completo, inteligencia mundial),
todos equivalentes a lo que ya hacían las tareas programadas. Quedan fuera a propósito la
cuarentena, el retiro de cuentas, la inscripción de roles, las aprobaciones y el interruptor de
emergencia: son decisiones ligadas a la identidad de Windows y siguen en consola.

**Quién puede lanzar.** Solo un servidor arrancado con permiso (`serve --actions`, o la aplicación
de escritorio) y solo si encuentra el `.venv` del checkout. La petición debe traer el origen del
propio terminal y la cabecera `X-Atlas-Action: run`; una página de otro sitio no puede enviarla
sin un preflight que se rechaza. Sin permiso, la API sigue siendo de solo lectura y lo declara
en `GET /api`.

**Un trabajo a la vez.** Un candado en `jobs/active.json` impide dos trabajos simultáneos, también
entre dos servidores sobre el mismo runtime, y se niega a lanzar si una tarea programada está
corriendo. Cada corrida deja `jobs/<run_id>/job.json` y `output.log`. Si la ventana que la lanzó
se cierra, la siguiente lectura la marca como interrumpida.

**Actividad visible.** `GET /api/activity` responde si hay un trabajo corriendo, en qué paso y
cuánto lleva; el último terminado; y el estado de las tareas programadas de Windows. La barra
superior del terminal lo muestra siempre.

**Monitor en vivo.** `GET /api/monitor` calcula desde DuckDB, por ticker: cierre, fecha, retornos
a 1, 5, 21, 63 y 252 sesiones, volatilidad, distancia al máximo de 52 semanas, volumen relativo,
peso en la cartera simulada y sesiones de atraso frente al calendario NYSE. Devuelve además una
lista de atención ordenada por severidad, cada entrada con el trabajo que la resuelve.

**Sin datos de demostración.** Se elimina `demo.ts`. Un recurso que no responde muestra el error.

**Interfaz.** Tablas densas, tipografía monoespaciada para cifras, una línea de comandos y seis
pantallas (Monitor, Empresa, Quant, Fase 4, Mundo, Trabajos). Se eliminan portadas, citas,
anillos de puntaje y avisos repetidos; queda una sola línea de límites en el pie.

**Fallos que dejan de ser silenciosos.** `run-daily.ps1` propaga el código de salida; `daily`
informa el estado por ticker y devuelve 3 si algún precio no se actualizó. `Warehouse.connect`
espera hasta 20 segundos cuando otro proceso tiene abierta la base, en lugar de abortar la corrida.

## Alternativas descartadas

- Mantener la API de solo lectura y lanzar con accesos directos: no resuelve ver el progreso ni
  el resultado dentro del terminal.
- Ejecutar los ciclos dentro del proceso del servidor: un fallo tumbaría la ventana y el código
  congelado quedaría desfasado del checkout.
- Botón de detener: matar un proceso a mitad de una escritura de ledger arriesga la cadena de
  hashes. Se deja para cuando exista un punto de parada cooperativo.

## Consecuencias y límites

`AGENTS.md` y `SAFETY.md` cambian de "la API solo admite GET" a "la API solo lanza trabajos del
catálogo cerrado". Los trabajos corren con la configuración del checkout y pueden usar red
(SEC, Tiingo, fuentes mundiales), igual que las tareas programadas. No hay órdenes, bróker ni
recomendaciones: `recommendation: null`, `investment_ready: false`, `live_trading: false`.
Un trabajo en curso no se puede cancelar desde el terminal.
