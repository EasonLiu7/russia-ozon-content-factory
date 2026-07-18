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
