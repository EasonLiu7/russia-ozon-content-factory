from sqlalchemy.orm import Session

from app.core.security import AuthenticatedPrincipal
from app.modules.accounts.models import Account, AccountRole, Role
from app.modules.accounts.service import DatabaseSessionIssuer


def test_one_account_can_hold_all_business_roles() -> None:
    account = Account(email_normalized="owner@example.com", password_hash="not-a-real-hash")
    account.roles = [AccountRole(role=role) for role in Role]

    assert account.can("import:create")
    assert account.can("audit:read")
    assert account.can("content:approve")
    assert account.can("export:create")


def test_no_distinct_approver_switch_exists() -> None:
    account = Account(email_normalized="owner@example.com", password_hash="not-a-real-hash")

    assert not hasattr(account, "requires_distinct_approver")


def test_principal_exposes_immutable_role_and_capability_unions() -> None:
    account = Account(email_normalized="owner@example.com", password_hash="not-a-real-hash")
    account.roles = [AccountRole(role=role) for role in Role]

    principal = account.to_principal()

    assert principal.email_normalized == "owner@example.com"
    assert principal.roles == frozenset({"operator", "reviewer", "publisher"})
    assert principal.capabilities == frozenset(
        {
            "import:create",
            "import:confirm",
            "audit:read",
            "product:read",
            "sku:configure",
            "content:edit",
            "content:approve",
            "version:freeze",
            "export:create",
            "ozon:publish_confirm",
        }
    )


def test_existing_session_resolves_new_capability_from_current_role_union(
    session: Session,
) -> None:
    account = Account(email_normalized="owner@example.com", password_hash="not-a-real-hash")
    account.roles = [AccountRole(role=Role.OPERATOR)]
    session.add(account)
    session.flush()
    issuer = DatabaseSessionIssuer(session=session)
    issued = issuer.issue(
        principal=AuthenticatedPrincipal(
            account_id=account.id,
            email_normalized=account.email_normalized,
            roles=frozenset({"operator"}),
            capabilities=frozenset(
                {"import:create", "import:confirm", "product:read", "sku:configure"}
            ),
        )
    )
    session.flush()

    resolved = issuer.resolve(raw_token=issued.raw_token)

    assert resolved is not None
    assert "audit:read" in resolved.capabilities
