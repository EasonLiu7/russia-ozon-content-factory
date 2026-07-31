from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GeneratedPreview:
    provider_mode: str
    title: str
    bullets: tuple[str, ...]
    description: str
    specifications: dict[str, str]
    blockers: tuple[str, ...]


_SPEC_LABELS = {
    "material": "Материал",
    "color": "Цвет",
    "capacity": "Объём",
    "dimensions": "Размер",
    "weight": "Вес",
    "package_quantity": "Количество в упаковке",
}


def generate_russian_preview(payload: dict[str, object]) -> GeneratedPreview:
    """Build a traceable Russian preview only from frozen, confirmed facts."""
    facts = payload.get("facts")
    values: dict[str, str] = {}
    if isinstance(facts, list):
        for fact in facts:
            if not isinstance(fact, dict):
                continue
            key = fact.get("fact_key")
            value = fact.get("value")
            unit = fact.get("unit")
            if isinstance(key, str) and isinstance(value, str) and value.strip():
                values[key] = (
                    f"{value.strip()} {unit}".strip()
                    if isinstance(unit, str)
                    else value.strip()
                )
    name = values.get("product_name", "")
    if not name:
        return GeneratedPreview(
            provider_mode="TEMPLATE_PREVIEW",
            title="",
            bullets=(),
            description="",
            specifications={},
            blockers=("PRODUCT_NAME_REQUIRED",),
        )
    material = values.get("material")
    title = f"{name} — {material}" if material else name
    specs = {key: value for key, value in values.items() if key in _SPEC_LABELS}
    bullets = tuple(f"{_SPEC_LABELS[key]}: {value}" for key, value in specs.items())
    description_parts = [name]
    description_parts.extend(
        f"{_SPEC_LABELS[key]}: {value}." for key, value in specs.items()
    )
    return GeneratedPreview(
        provider_mode="TEMPLATE_PREVIEW",
        title=title[:200],
        bullets=bullets,
        description=" ".join(description_parts),
        specifications=specs,
        blockers=(),
    )
