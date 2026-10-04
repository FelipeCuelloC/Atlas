"""Immutable private PDF objects and import receipts, isolated from financial ledgers."""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from datetime import UTC, datetime
from hashlib import sha256 as hash_bytes
from pathlib import Path

from atlas_finance.academic import AcademicError, load_catalog, require_id
from atlas_finance.runtime import config_root

MAX_PDF_BYTES = 32 * 1024 * 1024
HASH_PATTERN = re.compile(r"[a-f0-9]{64}\Z")
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


class LibraryError(ValueError):
    """Actionable library failure; no silent repair or overwrite."""


class LibraryStore:
    def __init__(self, runtime_root: Path) -> None:
        self.root = runtime_root.resolve() / "library"
        with _LOCKS_GUARD:
            self._lock = _LOCKS.setdefault(str(self.root), threading.RLock())

    def _safe(self, path: Path) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self.root):
            raise LibraryError("Ruta de Biblioteca fuera de la raíz permitida")
        return resolved

    def _paper(self, paper_id: str) -> str:
        try:
            require_id(paper_id)
            catalog = load_catalog(config_root() / "academic_catalog.json")
            if paper_id not in {p["paper_id"] for p in catalog["papers"]}:
                raise LibraryError("El paper no existe en el catálogo académico")
        except AcademicError as exc:
            raise LibraryError(str(exc)) from exc
        return paper_id

    @staticmethod
    def _hash(value: str) -> str:
        if not isinstance(value, str) or not HASH_PATTERN.fullmatch(value):
            raise LibraryError("Hash de versión inválido: se requiere SHA-256")
        return value

    @staticmethod
    def _metadata(value: str, field: str) -> str:
        if not isinstance(value, str) or not value.strip() or len(value) > 2048:
            raise LibraryError(f"{field}: texto obligatorio de hasta 2048 caracteres")
        if any(ord(character) < 32 for character in value):
            raise LibraryError(f"{field}: no se permiten caracteres de control")
        return value.strip()

    def _publish(self, path: Path, content: bytes) -> None:
        """Publish exclusively via hard link; never replace an existing version."""
        path = self._safe(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._safe(path.parent)
        fd, temporary = tempfile.mkstemp(prefix=".import-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(temporary, path)
            except FileExistsError:
                if path.read_bytes() != content:
                    raise LibraryError("Objeto existente distinto: no se sobrescribió") from None
        finally:
            Path(temporary).unlink(missing_ok=True)

    def import_pdf(
        self, paper_id: str, content: bytes, *, source: str, rights_basis: str
    ) -> dict[str, object]:
        self._paper(paper_id)
        source = self._metadata(source, "source")
        rights_basis = self._metadata(rights_basis, "rights_basis")
        if not content or len(content) > MAX_PDF_BYTES:
            raise LibraryError("PDF vacío o mayor a 32 MiB")
        if not content.startswith(b"%PDF-") or b"%%EOF" not in content[-4096:]:
            raise LibraryError("Archivo PDF inválido o truncado; revise la descarga")
        digest = hash_bytes(content).hexdigest()
        object_path = self._safe(self.root / "objects" / f"{digest}.pdf")
        receipt_path = self._safe(self.root / "receipts" / paper_id / f"{digest}.json")
        with self._lock:
            lock_path = self._safe(self.root / ".import.lock")
            try:
                self.root.mkdir(parents=True, exist_ok=True)
                try:
                    lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                except FileExistsError as exc:
                    raise LibraryError(
                        "Biblioteca ocupada: espere la importación; si hubo un cierre abrupto, "
                        "revise .import.lock antes de retirarlo manualmente"
                    ) from exc
                try:
                    os.close(lock_fd)
                    if receipt_path.exists():
                        self.resolve_pdf(paper_id, digest)
                        return self._read_receipt(receipt_path, paper_id, digest)
                    self._publish(object_path, content)
                    receipt = {
                        "schema_version": 1,
                        "paper_id": paper_id,
                        "sha256": digest,
                        "size_bytes": len(content),
                        "source": source,
                        "rights_basis": rights_basis,
                        "redistribution_license": None,
                        "imported_at": datetime.now(UTC).isoformat(),
                        "readability": "pending_viewer_check",
                        "human_review": None,
                    }
                    self._publish(
                        receipt_path,
                        (json.dumps(receipt, ensure_ascii=False, indent=2) + "\n").encode(),
                    )
                    return receipt
                finally:
                    lock_path.unlink(missing_ok=True)
            except OSError as exc:
                raise LibraryError(f"No se pudo importar el PDF: {exc}") from exc

    def _read_receipt(self, path: Path, paper_id: str, digest: str) -> dict[str, object]:
        try:
            receipt = json.loads(self._safe(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise LibraryError(f"Recibo ilegible: {exc}") from exc
        if not isinstance(receipt, dict) or (
            receipt.get("schema_version") != 1
            or receipt.get("paper_id") != paper_id
            or receipt.get("sha256") != digest
        ):
            raise LibraryError("Recibo inválido: identidad de versión inconsistente")
        return receipt

    def list_versions(self, paper_id: str) -> list[dict[str, object]]:
        self._paper(paper_id)
        folder = self._safe(self.root / "receipts" / paper_id)
        if not folder.exists():
            return []
        versions = []
        for path in sorted(folder.glob("*.json")):
            digest = self._hash(path.stem)
            receipt = self._read_receipt(path, paper_id, digest)
            self.resolve_pdf(paper_id, digest)
            versions.append(receipt)
        return versions

    def resolve_pdf(self, paper_id: str, sha256: str) -> Path:
        self._paper(paper_id)
        digest = self._hash(sha256)
        receipt_path = self._safe(self.root / "receipts" / paper_id / f"{digest}.json")
        path = self._safe(self.root / "objects" / f"{digest}.pdf")
        if not receipt_path.is_file() or not path.is_file():
            raise LibraryError("PDF no disponible: importe esta versión desde una fuente legítima")
        receipt = self._read_receipt(receipt_path, paper_id, digest)
        try:
            size = path.stat().st_size
            if size > MAX_PDF_BYTES or size != receipt.get("size_bytes"):
                raise LibraryError("Fallo de integridad: tamaño del PDF inconsistente")
            if hash_bytes(path.read_bytes()).hexdigest() != digest:
                raise LibraryError("Fallo de integridad: hash del PDF inconsistente")
        except OSError as exc:
            raise LibraryError(f"No se pudo leer el PDF: {exc}") from exc
        return path
