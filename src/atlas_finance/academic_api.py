"""Library read projections and an explicit, narrowly scoped import action."""

from __future__ import annotations

from pathlib import Path

from atlas_finance.academic import AcademicError, load_catalog, load_methods, methods_for_module
from atlas_finance.academic_library import LibraryStore
from atlas_finance.runtime import config_root


class AcademicApi:
    def __init__(self, runtime_root: Path, *, actions: bool = False) -> None:
        self.store = LibraryStore(runtime_root)
        self.actions = actions

    def project(self, segments: list[str], query: dict[str, list[str]]) -> dict[str, object]:
        catalog = load_catalog(config_root() / "academic_catalog.json")
        methods = load_methods(config_root() / "academic_methods.json", catalog)
        common = {
            "schema_version": 1,
            "recommendation": None,
            "investment_ready": False,
            "live_trading": False,
            "library_actions_enabled": self.actions,
        }
        if segments == ["api", "library", "methods"]:
            module = query.get("module", [""])[0]
            items = methods_for_module(methods, module) if module else methods["methods"]
            return {**common, "methods": items}
        papers = []
        if segments == ["api", "library"]:
            selected = catalog["papers"]
        elif len(segments) == 4 and segments[:3] == ["api", "library", "papers"]:
            selected = [p for p in catalog["papers"] if p["paper_id"] == segments[3]]
            if not selected:
                raise AcademicError("Paper no encontrado en el catálogo")
        else:
            raise AcademicError("Ruta de Biblioteca desconocida")
        for paper in selected:
            versions = self.store.list_versions(paper["paper_id"])
            papers.append(
                {
                    **paper,
                    "versions": versions,
                    "pdf_status": "local_available" if versions else "not_imported",
                    "pdf_reason": None
                    if versions
                    else "Importación legítima pendiente; "
                    "acceso y licencia sin verificación automática.",
                    "methods": [
                        m
                        for m in methods["methods"]
                        if any(r["paper_id"] == paper["paper_id"] for r in m["references"])
                    ],
                }
            )
        return {**common, "papers": papers, "methods": methods["methods"]}
