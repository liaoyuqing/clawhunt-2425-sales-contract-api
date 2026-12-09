"""The generated OpenAPI document is part of the deliverable."""

from __future__ import annotations

from app.main import create_app

EXPECTED_PATHS = {
    "/api/sales/quotes/{quote_id}/contract",
    "/api/sales/contracts",
    "/api/sales/contracts/{contract_id}",
    "/api/sales/contracts/{contract_id}/void",
    "/api/sales/contracts/{contract_id}/attachments",
}


def test_documented_paths_are_present():
    schema = create_app().openapi()
    assert EXPECTED_PATHS <= set(schema["paths"])


def test_patch_documents_the_editable_fields_only():
    schema = create_app().openapi()
    patch_schema = schema["components"]["schemas"]["PatchContractRequest"]
    properties = set(patch_schema["properties"])
    assert properties == {"signer_name", "signer_title", "signer_mobile", "template_id", "template_version"}


def test_error_component_and_statuses_are_documented():
    schema = create_app().openapi()
    assert "ErrorBody" in schema["components"]["schemas"]
    responses = schema["paths"]["/api/sales/contracts/{contract_id}"]["patch"]["responses"]
    assert {"200", "404", "409", "422"} <= set(responses)
    generation = schema["paths"]["/api/sales/quotes/{quote_id}/contract"]["post"]["responses"]
    assert {"201", "409", "422"} <= set(generation)
