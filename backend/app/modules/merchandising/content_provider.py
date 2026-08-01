from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Mapping

from app.modules.publication.ozon_provider import UrllibJsonTransport


class LocalizedContentError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class LocalizedContent:
    title: str
    bullet_points: tuple[str, ...]
    description: str
    specifications: dict[str, str]
    category_query: str


class OpenAICompatibleContentProvider:
    """Generate market-localized copy from editable source data.

    The provider is deliberately isolated from persistence. Callers can retry a
    failed request without corrupting the previous accepted draft.
    """

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        transport: UrllibJsonTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._transport = transport or UrllibJsonTransport()

    def generate(self, source: Mapping[str, object]) -> LocalizedContent:
        if not self._base_url or not self._api_key or not self._model:
            raise LocalizedContentError("AI_CONTENT_PROVIDER_NOT_CONFIGURED")
        prompt = {
            "task": "Create accurate Ozon Russia product copy in Russian",
            "rules": [
                "Use only supplied facts; never invent certifications, materials or dimensions",
                "Translate and localize for Russian buyers instead of copying Chinese text",
                "Return strict JSON with title, bullet_points, description, specifications, category_query",
                "category_query must be a short Russian Ozon category or product-type phrase",
                "Title and description must contain Cyrillic text",
            ],
            "source": dict(source),
        }
        try:
            response = self._transport.post_json(
                url=f"{self._base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                payload={
                    "model": self._model,
                    "temperature": 0.2,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {
                            "role": "system",
                            "content": "You are a Russian ecommerce localization specialist. Output JSON only.",
                        },
                        {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
                    ],
                },
                timeout_seconds=self._timeout_seconds,
            )
            choices = response.get("choices")
            if not isinstance(choices, list) or not choices:
                raise ValueError("choices")
            message = choices[0].get("message") if isinstance(choices[0], Mapping) else None
            content = message.get("content") if isinstance(message, Mapping) else None
            decoded = json.loads(content) if isinstance(content, str) else None
            if not isinstance(decoded, dict):
                raise ValueError("content")
            title = str(decoded.get("title", "")).strip()
            description = str(decoded.get("description", "")).strip()
            bullets = decoded.get("bullet_points")
            specifications = decoded.get("specifications")
            category_query = str(decoded.get("category_query", "")).strip()
            if (
                not title
                or not description
                or not any("а" <= value.casefold() <= "я" for value in title + description)
                or not isinstance(bullets, list)
                or not all(isinstance(value, str) and value.strip() for value in bullets)
                or not isinstance(specifications, dict)
                or len(category_query) < 2
            ):
                raise ValueError("localized payload")
            return LocalizedContent(
                title=title,
                bullet_points=tuple(value.strip() for value in bullets[:20]),
                description=description,
                specifications={str(key): str(value) for key, value in specifications.items()},
                category_query=category_query,
            )
        except LocalizedContentError:
            raise
        except Exception as error:  # transport errors are normalized for recoverable UI states
            raise LocalizedContentError("AI_CONTENT_GENERATION_FAILED") from error
