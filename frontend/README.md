# Terminal de Atlas

Interfaz React/Vite sobre la API local. Lee todo por la API; nunca toca el runtime ni secretos.

## Reglas de la interfaz

- Cada elemento responde una pregunta o ejecuta una acción. Lo que no hace ninguna de las dos se
  quita.
- Sin datos de demostración. Un recurso que no responde muestra su error.
- Cifras en monoespaciada, alineadas a la derecha; verde y rojo solo para signo o estado.
- Un único aviso de límites, en el pie.

## Estructura

| Archivo | Contenido |
|---|---|
| `src/App.tsx` | Barra de actividad, línea de comandos, pestañas, atajos y lanzamiento de trabajos |
| `src/screens/Monitor.tsx` | Watchlist ordenable, lista de atención, tareas nocturnas |
| `src/screens/Company.tsx` | Precio, mercado, escenarios, ratios, pendientes, búsqueda en presentaciones |
| `src/screens/Quant.tsx` | Corrida, torneo unificado, curvas, pronósticos, capacidad, costos |
| `src/screens/Phase4.tsx` | Compuerta, diagnóstico, precios de posiciones, sesiones por pronóstico |
| `src/screens/World.tsx` | Presión por entidad, eventos, comercio, propuestas |
| `src/screens/Jobs.tsx` | Catálogo de trabajos, salida en vivo, historial, tareas de Windows, pendientes |
| `src/hooks.ts` | `useApi`: carga, sondeo y error de un recurso |
| `src/format.ts` | Formato de números, fechas y duraciones |

## Desarrollo

Desde la raíz del repositorio:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime serve --actions
.\scripts\run-frontend.ps1
```

La interfaz queda en `http://127.0.0.1:5173`. Para usar otra API define `VITE_ATLAS_API_URL`
antes de iniciar Vite. Sin `--actions` los botones de trabajo quedan deshabilitados.

## Límites

- Investigación únicamente; no genera recomendaciones.
- Solo puede lanzar los cinco trabajos del catálogo de `jobs.py`. No envía órdenes.
