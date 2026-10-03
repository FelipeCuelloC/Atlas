# Etapa 24 · Terminal operable

## Resultado

Atlas v0.24 deja de ser una vitrina. El terminal responde tres preguntas sin abrir una consola:
qué está haciendo Atlas ahora, qué necesita atención y cómo pedirle un trabajo. La decisión y sus
alternativas están en [ADR 0029](adr/0029-operable-terminal.md).

## Definición de terminado

1. La barra superior dice en todo momento si Atlas trabaja (qué trabajo, qué paso, cuánto lleva)
   o está quieto (último resultado y próxima tarea programada).
2. Cinco trabajos se lanzan desde el terminal o con `run <trabajo>` en la línea de comandos, con
   salida en vivo e historial. Solo uno corre a la vez.
3. Ninguna acción ligada a la identidad del dueño está en el catálogo.
4. El Monitor calcula precios, retornos y atraso desde la base, no desde un índice guardado.
5. La lista de atención nombra cada problema y ofrece el trabajo que lo resuelve.
6. No existen datos de demostración: un recurso sin respuesta muestra su error.
7. Una ingesta que no actualiza precios termina con código distinto de cero.
8. Pruebas sin red, Ruff, TypeScript, build y verificación en navegador contra la instalación.

## Uso

Abrir Atlas desde su icono. Sin empaquetar:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime serve --terminal --actions
```

| Tecla o comando | Efecto |
|---|---|
| `1` a `6` | Monitor, Empresa, Quant, Fase 4, Mundo, Trabajos |
| `/` | Ir a la línea de comandos |
| `AAPL` | Abrir la empresa |
| `run datos` · `run quant` · `run fase4` · `run ciclo` · `run mundo` | Lanzar un trabajo |
| `?` | Ayuda |

## Qué cambió en pantalla

| Antes | Ahora |
|---|---|
| Portada con lema, cita y órbita decorativa | Tabla de la watchlist con retornos, volatilidad, atraso y peso en el modelo |
| Tarjetas "Research readiness" y cifras sueltas | Lista de atención con botón de arreglo |
| Tres tablas separadas en Quant Lab más un anillo de puntaje | Una tabla por estrategia: en muestra, fuera de muestra, deflactado y con costo alto |
| Página de evidencia con las portadas de los 10-K | Ratios por año, escenarios frente al cierre y búsqueda en el texto de las presentaciones |
| Avisos de "no es recomendación" en cada tarjeta | Una línea en el pie |
| Datos de demostración cuando algo fallaba | El error |

## Verificación · 3 de octubre de 2026

- Suite completa: 346 pruebas sin red. Las nuevas cubren el motor de trabajos (pasos, fallo,
  exclusión, corrida huérfana, catálogo cerrado), el `POST` (origen, cabecera, servidor sin
  permiso) y el monitor (retornos, atraso por calendario, base ausente).
- Contra la instalación real, desde el terminal:
  - «Actualizar datos» actualizó 10 de 10 tickers al 2 de octubre en 84 segundos. La ingesta
    nocturna llevaba sin completarse desde el 29 de septiembre sin que nada lo reportara.
  - «Correr quant» terminó en 114 segundos: corrida `quant-20261003T061404418502Z-acc28ce0` y
    pronóstico 21 sellado (`forward-2026-10-03-7bd095f6ce47`, decisión del 30 de septiembre), el
    primero válido desde la cuarentena. Peso máximo 38,9 %.
  - `run fase4` desde la línea de comandos: ciclo `phase4-20261003T061618594769Z-70db9998`,
    `collecting_evidence`, reconciliación y continuidad aprobadas, cero sesiones faltantes.
  - La lista de atención pasó de tres entradas a un aviso: los tres borradores de Ollama
    (`qwen3:4b`) fueron rechazados por el validador de citas.

- El acceso directo del Escritorio abre la ventana, la API reporta trabajos habilitados, un
  segundo doble clic no abre otra y al cerrar no queda ningún proceso.

## Límites

- Windows bloqueó el ejecutable sin firma; el acceso directo usa el intérprete firmado del
  proyecto (ver la actualización en `docs/STAGE_23.md`).

- Un trabajo en curso no se puede cancelar desde el terminal.
- Si se cierra la ventana durante un trabajo, el proceso termina por su cuenta pero queda
  registrado como interrumpido.
- «Correr quant» no informa progreso hasta terminar.
- Atlas todavía no investiga por su cuenta: los trabajos son los ciclos existentes. El
  laboratorio econométrico y la fábrica continua son las etapas siguientes.
