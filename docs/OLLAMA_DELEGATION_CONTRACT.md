# Contrato de delegación local a Ollama

Ollama es un trabajador de borradores, no una autoridad. Atlas puede enviarle hasta ocho fragmentos
de formularios SEC ya almacenados para redactar observaciones y preguntas preliminares.

## Límites duros

- El endpoint debe ser HTTP local (`127.0.0.1`, `localhost` o `::1`).
- No se envían claves, variables de entorno, órdenes de bróker ni archivos fuera del paquete.
- El texto de formularios es dato no confiable y nunca se interpreta como instrucción.
- Ollama no calcula ratios, valoración, señales, tamaño de posición ni controles de riesgo.
- Cada observación debe citar uno o más `fragment_id` entregados; una cita inventada invalida todo el
  borrador.
- La salida queda `draft_unreviewed` y no modifica automáticamente una tesis.

## Flujo diario

El piloto vive en `config/watchlist.json`. Para auditar únicamente lo disponible localmente:

```powershell
.\scripts\run-daily.ps1 -Offline
```

Para actualizar fuentes almacenadas y pedir borradores al modelo local configurado:

```powershell
.\scripts\run-daily.ps1 -OllamaModel qwen3:4b
```

Cada ejecución genera `daily.json`, `tasks.json` y, si pasan la validación, borradores JSON por
ticker. Si una fuente, clave o dossier falta, Atlas propone una tarea explícita y continúa con los
demás emisores. `scripts/install-daily-task.ps1` permite registrar después una tarea diaria de
Windows; el registro no se ejecuta automáticamente durante la instalación del código.

La política diaria predeterminada es `changes`: Ollama solo recibe trabajo si el comparador
determinista detectó un formulario nuevo o una desviación material. `-OllamaAll` permite forzar una
lectura completa de la lista. Una corrida estable no desperdicia minutos de cómputo ni crea
borradores redundantes.
