# ADR 0028 · Aplicación de escritorio

Fecha: 2026-10-03. Estado: aceptado para v0.23.

## Contexto

Abrir Atlas exigía dos terminales: la API de lectura y un servidor Vite de desarrollo. La API no
servía el frontend y `runtime.py` localizaba la instalación a partir de la ruta del código, lo
que no funciona dentro de un ejecutable.

## Decisión

**Un solo proceso.** La API de lectura sirve también el build del terminal. El lanzador
`atlas_finance.desktop.app` toma un puerto libre de loopback, arranca el servidor en un hilo y
abre una ventana nativa con pywebview (WebView2 en Windows). Al cerrar la ventana el servidor se
detiene. Un mutex con nombre garantiza una sola ventana; un segundo arranque enfoca la existente.

**Empaquetado.** PyInstaller en modo carpeta, sin consola, con el build del frontend y `config/`
dentro del paquete. `scripts/build-desktop.ps1` construye; `scripts/install-desktop.ps1` copia el
paquete a `%LOCALAPPDATA%\Programs\Atlas` y crea accesos directos en el Escritorio y el menú
Inicio. No requiere permisos de administrador.

**Runtime existente.** El instalador escribe `%LOCALAPPDATA%\Atlas\atlas-home.json` con
`runtime_root`, `config_root` y `source_root`. El ejecutable lee ese puntero; si falta, se niega a
arrancar en lugar de crear un runtime paralelo. En un checkout de código el puntero se ignora y
el comportamiento no cambia. La configuración se lee del checkout, la misma que usan las tareas
programadas.

**Qué contiene el ejecutable.** Terminal, API de lectura y lanzador. Los ciclos de investigación
siguen corriendo desde el checkout con su `.venv`.

## Componentes externos

| Componente | Licencia | Papel | Superficie |
|---|---|---|---|
| pywebview 6 | BSD-3-Clause | Ventana nativa | Carga solo el origen loopback propio |
| pythonnet (dependencia) | MIT | Puente a WebView2 | Solo dentro del lanzador |
| PyInstaller 6 | GPL-2.0 con excepción de bootloader | Empaquetado | Solo en build; no se distribuye código de Atlas bajo GPL |

Ambos viven en el extra opcional `[desktop]`. El núcleo no los importa.

## Alternativas descartadas

- Tauri con backend congelado: más pulido, pero añade una cadena Rust y más trabajo.
- Acceso directo que abre el navegador: no es una aplicación ni tiene instancia única.
- Descargar Python en el primer arranque, como hace OpenBB: incompatible con uso offline y auditable.

## Consecuencias y límites

El paquete pesa unos 240 MB. Código nuevo exige reconstruir e instalar. La aplicación abre DuckDB
en lectura por petición; una consulta que coincida con una escritura de las tareas programadas
puede fallar y se reintenta al refrescar.

La API sigue siendo solo `GET`, solo loopback y sin iniciar procesos. `recommendation: null`,
`investment_ready: false`, `live_trading: false`, órdenes cero.
