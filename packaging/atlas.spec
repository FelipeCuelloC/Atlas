# PyInstaller spec for the Atlas desktop shell. Build with scripts/build-desktop.ps1.
# The bundle holds the terminal, the read-only API and the launcher; research jobs keep
# running from the source checkout.
from pathlib import Path

root = Path(SPECPATH).parent

analysis = Analysis(
    [str(root / "packaging" / "atlas_desktop.py")],
    pathex=[str(root / "src")],
    datas=[
        (str(root / "frontend" / "dist"), "frontend_dist"),
        (str(root / "config"), "config"),
    ],
    hiddenimports=[],
    excludes=["pytest", "ruff", "tkinter"],
    noarchive=False,
)
archive = PYZ(analysis.pure)
executable = EXE(
    archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="Atlas",
    console=False,
    icon=str(root / "packaging" / "atlas.ico"),
)
bundle = COLLECT(executable, analysis.binaries, analysis.datas, name="Atlas")
