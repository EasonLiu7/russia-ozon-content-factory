from app.modules.content.generator import generate_russian_preview


def test_preview_uses_only_frozen_facts_and_marks_zero_cost_provider() -> None:
    result = generate_russian_preview(
        {
            "facts": [
                {"fact_key": "product_name", "value": "Дорожная сумка", "unit": None},
                {"fact_key": "material", "value": "Оксфорд", "unit": None},
                {"fact_key": "capacity", "value": "35", "unit": "л"},
            ]
        }
    )

    assert result.provider_mode == "TEMPLATE_PREVIEW"
    assert result.title == "Дорожная сумка — Оксфорд"
    assert "Объём: 35 л" in result.bullets
    assert result.specifications == {"material": "Оксфорд", "capacity": "35 л"}


def test_preview_fails_without_product_name_instead_of_inventing_one() -> None:
    result = generate_russian_preview(
        {"facts": [{"fact_key": "material", "value": "Сталь", "unit": None}]}
    )
    assert result.blockers == ("PRODUCT_NAME_REQUIRED",)
    assert result.title == ""
