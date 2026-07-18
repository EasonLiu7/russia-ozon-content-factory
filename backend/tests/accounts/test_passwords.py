import pytest

from app.core.security import PasswordPolicyError, PasswordService, normalize_email


def test_password_round_trip_uses_argon2id() -> None:
    service = PasswordService()
    raw = "这是一条足够长的安全口令 2026"

    encoded = service.hash(raw)

    assert raw not in encoded
    assert encoded.startswith("$argon2id$")
    assert service.verify(raw, encoded)


@pytest.mark.parametrize("raw", ["短密码", "x" * 129, "valid-length-but\nnewline"])
def test_password_policy_rejects_out_of_bounds_or_non_printable(raw: str) -> None:
    with pytest.raises(PasswordPolicyError):
        PasswordService().validate(raw)


def test_email_is_normalized_without_guessing_aliases() -> None:
    assert normalize_email(" Owner@Example.COM ") == "owner@example.com"
