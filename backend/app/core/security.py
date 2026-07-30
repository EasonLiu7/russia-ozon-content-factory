from dataclasses import dataclass
from uuid import UUID

from pwdlib import PasswordHash


@dataclass(frozen=True, slots=True)
class OrganizationAccess:
    organization_id: UUID
    organization_name: str
    organization_slug: str
    role: str
    capabilities: frozenset[str]
    business_spaces: tuple[tuple[UUID, str, str, str], ...]


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    account_id: UUID
    email_normalized: str
    roles: frozenset[str]
    capabilities: frozenset[str]
    organizations: tuple[OrganizationAccess, ...] = ()

    @property
    def default_organization_id(self) -> UUID | None:
        return self.organizations[0].organization_id if self.organizations else None


class PasswordPolicyError(ValueError):
    pass


class PasswordService:
    def __init__(self) -> None:
        self._hasher = PasswordHash.recommended()

    def validate(self, raw: str) -> None:
        if not 12 <= len(raw) <= 128 or not raw.isprintable():
            raise PasswordPolicyError("password must contain 12 to 128 printable Unicode characters")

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
