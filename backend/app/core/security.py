from dataclasses import dataclass
from uuid import UUID

from pwdlib import PasswordHash


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    account_id: UUID
    email_normalized: str
    roles: frozenset[str]
    capabilities: frozenset[str]


class PasswordPolicyError(ValueError):
    pass


class PasswordService:
    def __init__(self) -> None:
        self._hasher = PasswordHash.recommended()

    def validate(self, raw: str) -> None:
        if not 15 <= len(raw) <= 128 or not raw.isprintable():
            raise PasswordPolicyError("password must contain 15 to 128 printable Unicode characters")

    def hash(self, raw: str) -> str:
        self.validate(raw)
        return self._hasher.hash(raw)

    def verify(self, raw: str, encoded: str) -> bool:
        try:
            return self._hasher.verify(raw, encoded)
        except Exception:
            return False


def normalize_email(raw: str) -> str:
    value = raw.strip().casefold()
    local, separator, domain = value.partition("@")
    if not separator or not local or "." not in domain or any(char.isspace() for char in value):
        raise ValueError("invalid email")
    return value
