import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.accounts.models import Account
from app.modules.catalog.models import SourceProduct
from app.modules.tenancy.models import Organization
from app.modules.tenancy.session_scope import (
    CrossTenantSessionUse,
    activate_tenant_session,
)


def test_activated_session_hides_same_account_rows_from_other_organization(
    session: Session,
) -> None:
    account = Account(email_normalized="owner@example.test", password_hash="test-only")
    first = Organization(name="第一组织", slug="first")
    second = Organization(name="第二组织", slug="second")
    session.add_all([account, first, second])
    session.flush()
    first_product = SourceProduct(
        organization_id=first.id,
        account_id=account.id,
        source_platform="1688",
        supplier_product_id="first-product",
        canonical_product_url="https://detail.1688.com/offer/1.html",
    )
    second_product = SourceProduct(
        organization_id=second.id,
        account_id=account.id,
        source_platform="1688",
        supplier_product_id="second-product",
        canonical_product_url="https://detail.1688.com/offer/2.html",
    )
    session.add_all([first_product, second_product])
    session.flush()

    activate_tenant_session(session, first.id)

    visible = list(session.scalars(select(SourceProduct).order_by(SourceProduct.id)))
    assert visible == [first_product]
    session.expunge(second_product)
    assert session.get(SourceProduct, second_product.id) is None


def test_activated_session_assigns_new_rows_and_rejects_cross_tenant_mutation(
    session: Session,
) -> None:
    account = Account(email_normalized="owner@example.test", password_hash="test-only")
    first = Organization(name="第一组织", slug="first")
    second = Organization(name="第二组织", slug="second")
    session.add_all([account, first, second])
    session.flush()
    activate_tenant_session(session, first.id)
    product = SourceProduct(
        account_id=account.id,
        source_platform="1688",
        supplier_product_id="new-product",
        canonical_product_url="https://detail.1688.com/offer/3.html",
    )
    session.add(product)
    session.flush()
    assert product.organization_id == first.id

    foreign = SourceProduct(
        organization_id=second.id,
        account_id=account.id,
        source_platform="1688",
        supplier_product_id="foreign-product",
        canonical_product_url="https://detail.1688.com/offer/4.html",
    )
    session.add(foreign)
    with pytest.raises(CrossTenantSessionUse):
        session.flush()
