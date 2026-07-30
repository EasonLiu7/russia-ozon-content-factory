from uuid import UUID

from celery import shared_task  # type: ignore[import-untyped]
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.container import build_container
from app.modules.operations.catalog_sync import OzonCatalogSyncService
from app.modules.operations.commerce_sync import OzonCommerceSyncService
from app.modules.operations.fulfillment_sync import OzonFulfillmentSyncService
from app.modules.operations.finance_sync import OzonFinanceSyncService
from app.modules.operations.insight_sync import OzonInsightSyncService
from app.modules.operations.models import StorePlatformIdentity
from app.modules.publication.ozon_provider import OzonReadOnlyClient
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID
from app.modules.tenancy.models import (
    PlatformConnection,
    PlatformConnectionStatus,
    Store,
)
from app.modules.tenancy.session_scope import activate_tenant_session


@shared_task(
    name="operations.sync_ozon_catalog",
    autoretry_for=(),
    soft_time_limit=1500,
    time_limit=1560,
)  # type: ignore[misc]
def sync_ozon_catalog(
    organization_id: str,
    business_space_id: str,
    account_id: str,
    idempotency_key: str,
) -> None:
    try:
        tenant_id = UUID(organization_id)
        space_id = UUID(business_space_id)
        actor_id = UUID(account_id)
    except ValueError:
        return
    if tenant_id != INTERNAL_ORGANIZATION_ID:
        return
    settings = get_settings()
    if not settings.ozon_read_enabled:
        return
    container = build_container(settings)
    try:
        store_id = _ensure_internal_ozon_store(
            container.session_factory,
            organization_id=tenant_id,
            business_space_id=space_id,
            store_reference=settings.ozon_store_reference,
        )
        client = OzonReadOnlyClient(
            base_url=settings.ozon_api_base_url,
            client_id=settings.ozon_client_id.get_secret_value(),
            api_key=settings.ozon_api_key.get_secret_value(),
            store_reference=settings.ozon_store_reference,
            timeout_seconds=settings.ozon_timeout_seconds,
        )
        OzonCatalogSyncService(
            container.session_factory,
            organization_id=tenant_id,
            business_space_id=space_id,
            store_id=store_id,
            client=client,
        ).sync(
            idempotency_key=idempotency_key,
            requested_by_account_id=actor_id,
        )
    finally:
        container.close()


@shared_task(
    name="operations.sync_ozon_commerce",
    autoretry_for=(),
    soft_time_limit=1500,
    time_limit=1560,
)  # type: ignore[misc]
def sync_ozon_commerce(
    organization_id: str,
    business_space_id: str,
    account_id: str,
    idempotency_key: str,
) -> None:
    try:
        tenant_id = UUID(organization_id)
        space_id = UUID(business_space_id)
        actor_id = UUID(account_id)
    except ValueError:
        return
    if tenant_id != INTERNAL_ORGANIZATION_ID:
        return
    settings = get_settings()
    if not settings.ozon_read_enabled:
        return
    container = build_container(settings)
    try:
        store_id = _ensure_internal_ozon_store(
            container.session_factory,
            organization_id=tenant_id,
            business_space_id=space_id,
            store_reference=settings.ozon_store_reference,
        )
        client = OzonReadOnlyClient(
            base_url=settings.ozon_api_base_url,
            client_id=settings.ozon_client_id.get_secret_value(),
            api_key=settings.ozon_api_key.get_secret_value(),
            store_reference=settings.ozon_store_reference,
            timeout_seconds=settings.ozon_timeout_seconds,
        )
        OzonCommerceSyncService(
            container.session_factory,
            organization_id=tenant_id,
            business_space_id=space_id,
            store_id=store_id,
            client=client,
        ).sync(
            idempotency_key=idempotency_key,
            requested_by_account_id=actor_id,
        )
    finally:
        container.close()


@shared_task(
    name="operations.sync_ozon_fulfillment",
    autoretry_for=(),
    soft_time_limit=1500,
    time_limit=1560,
)  # type: ignore[misc]
def sync_ozon_fulfillment(
    organization_id: str,
    business_space_id: str,
    account_id: str,
    idempotency_key: str,
) -> None:
    try:
        tenant_id = UUID(organization_id)
        space_id = UUID(business_space_id)
        actor_id = UUID(account_id)
    except ValueError:
        return
    if tenant_id != INTERNAL_ORGANIZATION_ID:
        return
    settings = get_settings()
    if not settings.ozon_read_enabled:
        return
    container = build_container(settings)
    try:
        store_id = _ensure_internal_ozon_store(
            container.session_factory,
            organization_id=tenant_id,
            business_space_id=space_id,
            store_reference=settings.ozon_store_reference,
        )
        client = OzonReadOnlyClient(
            base_url=settings.ozon_api_base_url,
            client_id=settings.ozon_client_id.get_secret_value(),
            api_key=settings.ozon_api_key.get_secret_value(),
            store_reference=settings.ozon_store_reference,
            timeout_seconds=settings.ozon_timeout_seconds,
        )
        OzonFulfillmentSyncService(
            container.session_factory,
            organization_id=tenant_id,
            business_space_id=space_id,
            store_id=store_id,
            client=client,
        ).sync(
            idempotency_key=idempotency_key,
            requested_by_account_id=actor_id,
        )
    finally:
        container.close()


@shared_task(
    name="operations.sync_ozon_finance",
    autoretry_for=(),
    soft_time_limit=1500,
    time_limit=1560,
)  # type: ignore[misc]
def sync_ozon_finance(
    organization_id: str,
    business_space_id: str,
    account_id: str,
    idempotency_key: str,
) -> None:
    try:
        tenant_id, space_id, actor_id = (
            UUID(organization_id), UUID(business_space_id), UUID(account_id)
        )
    except ValueError:
        return
    if tenant_id != INTERNAL_ORGANIZATION_ID:
        return
    settings = get_settings()
    if not settings.ozon_read_enabled:
        return
    container = build_container(settings)
    try:
        store_id = _ensure_internal_ozon_store(
            container.session_factory,
            organization_id=tenant_id,
            business_space_id=space_id,
            store_reference=settings.ozon_store_reference,
        )
        client = OzonReadOnlyClient(
            base_url=settings.ozon_api_base_url,
            client_id=settings.ozon_client_id.get_secret_value(),
            api_key=settings.ozon_api_key.get_secret_value(),
            store_reference=settings.ozon_store_reference,
            timeout_seconds=settings.ozon_timeout_seconds,
        )
        OzonFinanceSyncService(
            container.session_factory,
            organization_id=tenant_id,
            business_space_id=space_id,
            store_id=store_id,
            client=client,
        ).sync(idempotency_key=idempotency_key, requested_by_account_id=actor_id)
    finally:
        container.close()


@shared_task(
    name="operations.sync_ozon_insights",
    autoretry_for=(),
    soft_time_limit=1500,
    time_limit=1560,
)  # type: ignore[misc]
def sync_ozon_insights(
    organization_id: str,
    business_space_id: str,
    account_id: str,
    idempotency_key: str,
) -> None:
    try:
        tenant_id, space_id, actor_id = (
            UUID(organization_id),
            UUID(business_space_id),
            UUID(account_id),
        )
    except ValueError:
        return
    if tenant_id != INTERNAL_ORGANIZATION_ID:
        return
    settings = get_settings()
    if not settings.ozon_read_enabled:
        return
    container = build_container(settings)
    try:
        store_id = _ensure_internal_ozon_store(
            container.session_factory,
            organization_id=tenant_id,
            business_space_id=space_id,
            store_reference=settings.ozon_store_reference,
        )
        client = OzonReadOnlyClient(
            base_url=settings.ozon_api_base_url,
            client_id=settings.ozon_client_id.get_secret_value(),
            api_key=settings.ozon_api_key.get_secret_value(),
            store_reference=settings.ozon_store_reference,
            timeout_seconds=settings.ozon_timeout_seconds,
        )
        OzonInsightSyncService(
            container.session_factory,
            organization_id=tenant_id,
            business_space_id=space_id,
            store_id=store_id,
            client=client,
        ).sync(idempotency_key=idempotency_key, requested_by_account_id=actor_id)
    finally:
        container.close()


def _ensure_internal_ozon_store(
    session_factory: sessionmaker[Session],
    *,
    organization_id: UUID,
    business_space_id: UUID,
    store_reference: str,
) -> UUID:
    display_name = store_reference.strip() or "Ozon 测试店铺"
    with session_factory.begin() as session:
        activate_tenant_session(session, organization_id)
        connection = session.scalar(
            select(PlatformConnection).where(
                PlatformConnection.organization_id == organization_id,
                PlatformConnection.business_space_id == business_space_id,
                PlatformConnection.platform_code == "OZON",
            )
        )
        if connection is None:
            connection = PlatformConnection(
                organization_id=organization_id,
                business_space_id=business_space_id,
                platform_code="OZON",
                display_name="Ozon Seller API",
                status=PlatformConnectionStatus.ACTIVE,
            )
            session.add(connection)
            session.flush()
        store = session.scalar(
            select(Store).where(
                Store.organization_id == organization_id,
                Store.business_space_id == business_space_id,
                Store.platform_connection_id == connection.id,
                Store.display_name == display_name,
            )
        )
        if store is None:
            store = Store(
                organization_id=organization_id,
                business_space_id=business_space_id,
                platform_connection_id=connection.id,
                display_name=display_name,
                is_active=True,
            )
            session.add(store)
            session.flush()
        identity = session.scalar(
            select(StorePlatformIdentity).where(
                StorePlatformIdentity.organization_id == organization_id,
                StorePlatformIdentity.store_id == store.id,
                StorePlatformIdentity.platform_code == "OZON",
                StorePlatformIdentity.market_code == "RU",
                StorePlatformIdentity.site_code == "OZON_RU",
            )
        )
        if identity is None:
            session.add(
                StorePlatformIdentity(
                    organization_id=organization_id,
                    business_space_id=business_space_id,
                    store_id=store.id,
                    platform_code="OZON",
                    market_code="RU",
                    site_code="OZON_RU",
                    external_store_id=display_name,
                    currency_code="RUB",
                    timezone_name="Europe/Moscow",
                )
            )
        session.flush()
        return UUID(str(store.id))
