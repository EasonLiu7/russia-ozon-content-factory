from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class QualityFinding:
    code: str
    field: str
    message: str


@dataclass(frozen=True, slots=True)
class QualityResult:
    passed: bool
    findings: tuple[QualityFinding, ...]


_FORBIDDEN_CLAIMS = (
    "лучший",
    "гарантированно лечит",
    "официально одобрено",
)


def evaluate_content_quality(
    *,
    title: str,
    bullets: list[str] | tuple[str, ...],
    description: str,
    blockers: list[str] | tuple[str, ...],
) -> QualityResult:
    findings: list[QualityFinding] = []
    if not title.strip():
        findings.append(QualityFinding("TITLE_REQUIRED", "title", "标题不能为空"))
    if not bullets or not any(value.strip() for value in bullets):
        findings.append(QualityFinding("BULLETS_REQUIRED", "bullets", "至少需要一个有效卖点"))
    if not description.strip():
        findings.append(QualityFinding("DESCRIPTION_REQUIRED", "description", "描述不能为空"))
    if blockers:
        findings.append(
            QualityFinding("FACT_BLOCKERS_PRESENT", "blockers", "仍有未解决的事实阻塞")
        )
    combined = " ".join([title, *bullets, description]).casefold()
    if any(claim in combined for claim in _FORBIDDEN_CLAIMS):
        findings.append(
            QualityFinding("FORBIDDEN_CLAIM", "content", "包含缺少证据支持的绝对化或功效声明")
        )
    return QualityResult(passed=not findings, findings=tuple(findings))
