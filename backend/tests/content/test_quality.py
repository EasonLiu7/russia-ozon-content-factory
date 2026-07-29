from app.modules.content.quality import evaluate_content_quality


def test_quality_gate_passes_a_complete_russian_draft() -> None:
    result = evaluate_content_quality(
        title="Органайзер для хранения",
        bullets=["Прочный материал", "Удобно использовать"],
        description="Органайзер подходит для хранения вещей дома.",
        blockers=[],
    )

    assert result.passed is True
    assert result.findings == ()


def test_quality_gate_blocks_missing_fields_and_unresolved_facts() -> None:
    result = evaluate_content_quality(
        title="",
        bullets=[],
        description="",
        blockers=["PRODUCT_NAME_REQUIRED"],
    )

    assert result.passed is False
    assert {finding.code for finding in result.findings} == {
        "TITLE_REQUIRED",
        "BULLETS_REQUIRED",
        "DESCRIPTION_REQUIRED",
        "FACT_BLOCKERS_PRESENT",
    }


def test_quality_gate_flags_forbidden_claims_without_guessing_policy_scope() -> None:
    result = evaluate_content_quality(
        title="Лучший товар",
        bullets=["Гарантированно лечит"],
        description="Официально одобрено без подтверждения.",
        blockers=[],
    )

    assert result.passed is False
    assert [finding.code for finding in result.findings] == ["FORBIDDEN_CLAIM"]
