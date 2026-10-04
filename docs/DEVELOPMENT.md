# Desarrollo local

Windows, PowerShell, Python 3.12 y Node 24. Desde la raíz de Atlas:

```powershell
.\scripts\setup.ps1
cd frontend
pnpm install --frozen-lockfile --ignore-scripts
pnpm typecheck
pnpm build
cd ..
.\.venv\Scripts\python.exe -m atlas_finance.desktop.app
```

No desactivar Smart App Control ni guardar credenciales en Git. Las pruebas centrales se
ejecutan con `python -m pytest`; Ruff con `python -m ruff check src tests`.
La configuración de foco se mantiene activa fuera de pruebas. Las regresiones CLI de los
módulos congelados usan una configuración desactivada solo mediante monkeypatch en pruebas;
no existe un bypass por variable de entorno dedicado al congelamiento.
