"""PyInstaller entry point for the Atlas desktop shell."""

from atlas_finance.desktop.app import main

if __name__ == "__main__":
    raise SystemExit(main())
