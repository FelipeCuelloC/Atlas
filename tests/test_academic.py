import copy
import json

import pytest

from atlas_finance.academic import AcademicError, load_catalog, load_methods, methods_for_module


def catalog(tmp_path):
    path = tmp_path / "catalog.json"
    payload = {
        "schema_version": 1,
        "papers": [
            {
                "paper_id": "test-paper",
                "title": "Test",
                "authors": ["Author"],
                "year": 2000,
                "identifier": "institution:test",
                "source_url": "https://example.edu/paper",
                "publication_type": "working_paper",
                "editorial_status": "unknown",
                "claims": [{"claim_id": "claim", "text": "Conditional claim"}],
            }
        ],
    }
    path.write_text(json.dumps(payload))
    return path, payload


def test_unknown_editorial_status_is_preserved(tmp_path):
    path, _ = catalog(tmp_path)
    assert load_catalog(path)["papers"][0]["editorial_status"] == "unknown"


def test_working_paper_is_not_peer_reviewed(tmp_path):
    path, _ = catalog(tmp_path)
    assert load_catalog(path)["papers"][0]["publication_type"] == "working_paper"


@pytest.mark.parametrize(
    "field,value",
    [
        ("paper_id", "../escape"),
        ("source_url", "file:///private"),
        ("year", True),
        ("editorial_status", "certain"),
    ],
)
def test_bad_catalog_values_are_actionable(tmp_path, field, value):
    path, payload = catalog(tmp_path)
    payload["papers"][0][field] = value
    path.write_text(json.dumps(payload))
    with pytest.raises(AcademicError, match=field):
        load_catalog(path)


def method():
    return {
        "method_id": "test-method",
        "module": "quant",
        "name": "Test method",
        "claim": "Estimate",
        "assumptions": ["Condition"],
        "limits": ["Limit"],
        "implementation_status": "proposed",
        "validation_status": "not_validated",
        "references": [
            {"paper_id": "test-paper", "claim_id": "claim", "relation": "supports", "page": None}
        ],
    }


def test_method_link_requires_existing_paper_and_claim(tmp_path):
    path, _ = catalog(tmp_path)
    methods = tmp_path / "methods.json"
    entry = method()
    entry["references"][0]["claim_id"] = "invented"
    methods.write_text(json.dumps({"schema_version": 1, "methods": [entry]}))
    with pytest.raises(AcademicError, match="claim"):
        load_methods(methods, load_catalog(path))


def test_retracted_paper_cannot_be_active_support(tmp_path):
    path, payload = catalog(tmp_path)
    payload["papers"][0]["editorial_status"] = "retracted"
    payload["papers"][0]["editorial_source"] = "https://example.edu/retraction"
    path.write_text(json.dumps(payload))
    methods = tmp_path / "methods.json"
    methods.write_text(json.dumps({"schema_version": 1, "methods": [method()]}))
    with pytest.raises(AcademicError, match="retracted"):
        load_methods(methods, load_catalog(path))


def test_coverage_lists_unmapped_methods(tmp_path):
    path, _ = catalog(tmp_path)
    entry = copy.deepcopy(method())
    entry["references"] = []
    methods = tmp_path / "methods.json"
    methods.write_text(json.dumps({"schema_version": 1, "methods": [entry]}))
    result = load_methods(methods, load_catalog(path))
    assert methods_for_module(result, "quant")[0]["references"] == []
    assert methods_for_module(result, "world") == []


@pytest.mark.parametrize("page,hash_value", [(1, None), (None, "a" * 64), (1, "../escape")])
def test_page_citation_requires_exact_version(tmp_path, page, hash_value):
    path, _ = catalog(tmp_path)
    entry = method()
    entry["references"][0].update(page=page, version_hash=hash_value)
    methods = tmp_path / "methods.json"
    methods.write_text(json.dumps({"schema_version": 1, "methods": [entry]}))
    with pytest.raises(AcademicError, match="version"):
        load_methods(methods, load_catalog(path))
