# Etapa 23 · Aplicación de escritorio

## Resultado

Atlas v0.23 se abre con doble clic desde el Escritorio. Una ventana nativa muestra el terminal
con los datos reales de la instalación; no hace falta abrir ninguna terminal. La decisión y sus
alternativas están en [ADR 0028](adr/0028-desktop-shell.md).

## Definición de terminado

1. La API sirve el build del terminal en la raíz, solo `GET` y solo loopback.
2. Ninguna ruta fuera del build ni tipo de archivo desconocido puede leerse.
3. El frontend de producción usa `/api` de su propio origen; desarrollo no cambia.
4. El ejecutable reutiliza el runtime existente mediante un puntero y nunca crea otro.
5. Una sola ventana: un segundo arranque enfoca la existente.
6. Build e instalación por usuario con accesos directos, sin permisos de administrador.
7. Pruebas, Ruff, TypeScript, build y arranque real del ejecutable contra la instalación.

## Uso

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[desktop]"
.\scripts\build-desktop.ps1
.\scripts\install-desktop.ps1
```

Sin empaquetar, el mismo terminal se sirve con:

```powershell
.\.venv\Scripts\python.exe -m atlas_finance --runtime .atlas-runtime serve --terminal
```

## Verificación · 3 de octubre de 2026

- Suite completa: 337 pruebas sin red. Las nuevas cubren el servidor de escritorio, el rechazo
  de recorridos de directorio, el puntero en modo congelado y el generador del icono.
- El ejecutable arrancó contra la instalación real: raíz y `/api/status` respondieron 200,
  `/api/phase4/status` devolvió los cuatro bloqueos vigentes y la consola del navegador quedó
  sin errores. El terminal mostró datos reales, no la vista de demostración.
- Un segundo arranque terminó con código 0 y quedó un solo proceso.

## Límites

El ejecutable es terminal, API de lectura y lanzador. No ejecuta ciclos, no escribe ledgers y no
puede enviar órdenes. Los cambios de código requieren reconstruir e instalar.

## Actualización del 3 de octubre (v0.24)

Smart App Control de Windows bloqueó el ejecutable reconstruido porque no está firmado. Desde
v0.24 el acceso directo abre la misma ventana con el `pythonw.exe` firmado del proyecto
(`-m atlas_finance.desktop.app`), así que corre siempre el código actual y no hay nada que
reconstruir tras un cambio de Python; el frontend sí requiere `build-desktop.ps1 -FrontendOnly`.
El paquete congelado sigue disponible con `install-desktop.ps1 -Frozen` para equipos que lo
permitan o cuando exista un certificado de firma. La protección de Windows no se modificó.
