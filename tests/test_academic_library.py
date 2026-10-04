import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

import pytest

from atlas_finance.academic_library import MAX_PDF_BYTES, LibraryError, LibraryStore

PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"


def store(tmp_path):
    return LibraryStore(tmp_path)


def put(library, content=PDF):
    return library.import_pdf(
        "markowitz-1952",
        content,
        source="https://example.edu/paper",
        rights_basis="Copia para lectura privada autorizada",
    )


def test_repeat_import_is_noop(tmp_path):
    library = store(tmp_path)
    first = put(library)
    path = library.resolve_pdf("markowitz-1952", first["sha256"])
    times = path.stat().st_mtime_ns
    assert put(library) == first
    assert len(library.list_versions("markowitz-1952")) == 1
    assert path.read_bytes() == PDF
    assert path.stat().st_mtime_ns == times


def test_same_paper_different_hash_preserves_versions(tmp_path):
    library = store(tmp_path)
    first, second = put(library), put(library, PDF.replace(b"1.4", b"1.5"))
    assert first["sha256"] != second["sha256"]
    assert len(library.list_versions("markowitz-1952")) == 2
    assert library.resolve_pdf("markowitz-1952", first["sha256"]).read_bytes() == PDF


def test_concurrent_import_has_one_receipt(tmp_path):
    library = store(tmp_path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        values = list(pool.map(lambda _: put(library), range(2)))
    assert values[0] == values[1]
    assert len(library.list_versions("markowitz-1952")) == 1


def test_unknown_paper_rejected_before_write(tmp_path):
    with pytest.raises(LibraryError, match="catálogo"):
        store(tmp_path).import_pdf("unknown-paper", PDF, source="local", rights_basis="private")
    assert not (tmp_path / "library").exists()


@pytest.mark.parametrize(
    "content",
    [b"not a pdf", b"%PDF-1.4\ntruncated", b"x" * (MAX_PDF_BYTES + 1)],
    ids=["wrong-header", "truncated", "oversize"],
)
def test_invalid_header_and_oversize_rejected(tmp_path, content):
    with pytest.raises(LibraryError):
        put(store(tmp_path), content)
    assert not (tmp_path / "library").exists()


def test_failed_write_does_not_publish_receipt(tmp_path, monkeypatch):
    library = store(tmp_path)

    def fail(*_):
        raise OSError("disk full")

    monkeypatch.setattr(library, "_publish", fail)
    with pytest.raises(LibraryError, match="disk full"):
        put(library)
    assert library.list_versions("markowitz-1952") == []


def test_tampered_pdf_not_served(tmp_path):
    library = store(tmp_path)
    receipt = put(library)
    library.resolve_pdf("markowitz-1952", receipt["sha256"]).write_bytes(b"changed")
    with pytest.raises(LibraryError, match="integridad"):
        library.resolve_pdf("markowitz-1952", receipt["sha256"])


def test_read_only_does_not_create_directories(tmp_path):
    assert store(tmp_path).list_versions("markowitz-1952") == []
    assert not (tmp_path / "library").exists()


def test_hash_and_path_inputs_rejected(tmp_path):
    library = store(tmp_path)
    with pytest.raises(LibraryError):
        library.resolve_pdf("../secrets", sha256(PDF).hexdigest())
    with pytest.raises(LibraryError):
        library.resolve_pdf("markowitz-1952", "../escape")


def test_directory_link_cannot_escape_library(tmp_path):
    runtime = tmp_path / "runtime"
    outside = tmp_path / "outside"
    runtime.mkdir()
    outside.mkdir()
    link = runtime / "library"
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(outside), str(link))
    else:
        link.symlink_to(outside, target_is_directory=True)
    try:
        with pytest.raises(LibraryError, match="fuera de la raíz"):
            put(store(runtime))
        assert list(outside.iterdir()) == []
    finally:
        # Only remove the link created by this test; never recurse into its target.
        if sys.platform == "win32":
            link.rmdir()
        else:
            link.unlink()
