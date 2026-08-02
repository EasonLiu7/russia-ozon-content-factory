from importlib import import_module


_MODEL_MODULES = (
    "app.modules.accounts.models",
    "app.modules.tenancy.models",
    "app.modules.audit.models",
    "app.modules.storage.models",
    "app.modules.catalog.models",
    "app.modules.imports.models",
    "app.modules.production.models",
    "app.modules.billing.models",
    "app.modules.evidence.models",
    "app.modules.sourcing.models",
    "app.modules.sourcing.automation_models",
    "app.modules.content.models",
    "app.modules.image_generation.models",
    "app.modules.publication.models",
    "app.modules.operations.models",
    "app.modules.merchandising.models",
    "app.modules.selection.models",
)


def register_models() -> None:
    """Register every ORM table on the shared SQLAlchemy metadata."""
    for module_name in _MODEL_MODULES:
        import_module(module_name)
