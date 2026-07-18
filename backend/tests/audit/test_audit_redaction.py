import pytest

from app.modules.audit.service import SecretFieldDetected, sanitize_audit_payload


@pytest.mark.parametrize(
    "payload",
    [
        {"cookie": "session=value"},
        {"access_token": "value"},
        {"nested": {"Private-Key": "value"}},
        {"items": [{"authorization": "Bearer value"}]},
        {"safe": {"browser_profile": "path"}},
    ],
)
def test_audit_payload_rejects_secret_fields(payload: object) -> None:
    with pytest.raises(SecretFieldDetected):
        sanitize_audit_payload(payload)


@pytest.mark.parametrize(
    "key",
    [
        "  AcCeSs - ToKeN  ",
        "Browser Profile",
        "PRIVATE__KEY",
        "authorization\tvalue",
    ],
)
def test_audit_payload_rejects_normalized_secret_key_variants(key: str) -> None:
    with pytest.raises(SecretFieldDetected):
        sanitize_audit_payload({key: "redacted"})


def test_audit_payload_rejects_depth_exceeding_eight_levels() -> None:
    payload: object = None
    for _ in range(9):
        payload = {"nested": payload}

    with pytest.raises(ValueError, match="maximum depth"):
        sanitize_audit_payload(payload)
