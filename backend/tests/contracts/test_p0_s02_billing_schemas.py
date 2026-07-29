import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import ValidationError


CONTRACTS = Path(__file__).parents[3] / "docs" / "contracts"


def _validator(name: str) -> Draft202012Validator:
    schema = json.loads((CONTRACTS / name).read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=FormatChecker())


def test_amounts_require_integers_and_price_versions() -> None:
    validator = _validator("ai-resource-ledger-entry.schema.json")
    valid = {
        "organization_id": "00000000-0000-0000-0000-000000000101",
        "kind": "settle",
        "amount_microunits": -100,
        "price_version": "ai-v1",
        "idempotency_key": "entry-1",
        "reference_type": "generation",
        "reference_id": "job-1",
    }
    validator.validate(valid)
    with pytest.raises(ValidationError):
        validator.validate({**valid, "amount_microunits": 1.5})
    with pytest.raises(ValidationError):
        validator.validate({key: value for key, value in valid.items() if key != "price_version"})


@pytest.mark.parametrize(
    ("schema_name", "forbidden_field"),
    [
        ("subscription-state.schema.json", "balance_microunits"),
        ("ai-resource-ledger-entry.schema.json", "byte_seconds"),
        ("storage-ledger-entry.schema.json", "balance_microunits"),
    ],
)
def test_three_contracts_reject_shared_balance_fields(
    schema_name: str, forbidden_field: str
) -> None:
    schema = json.loads((CONTRACTS / schema_name).read_text(encoding="utf-8"))
    assert forbidden_field not in schema["properties"]
    assert schema["additionalProperties"] is False
