from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from app.modules.image_generation.provider import (
    ImageGenerationError,
    ImageGenerationRequest,
    OpenAICompatibleImageProvider,
)


class RecordingTransport:
    def __init__(self, response: Mapping[str, Any] | Exception) -> None:
        self.response = response
        self.calls: list[tuple[str, dict[str, str], dict[str, object], float]] = []

    def post_json(
        self,
        *,
        url: str,
        headers: dict[str, str],
        payload: dict[str, object],
        timeout_seconds: float,
    ) -> Mapping[str, Any]:
        self.calls.append((url, headers, payload, timeout_seconds))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def test_provider_builds_an_openai_compatible_gpt_image_2_request() -> None:
    transport = RecordingTransport(
        {"data": [{"b64_json": "c3ludGhldGljLWltYWdl"}], "created": 1_785_321_000}
    )
    provider = OpenAICompatibleImageProvider(
        base_url="https://images.example.com/v1",
        api_key="test-secret-value",
        model="gpt-image-2",
        timeout_seconds=180,
        transport=transport,
    )

    result = provider.generate(
        ImageGenerationRequest(
            prompt="保持商品结构不变，生成俄语电商白底主图",
            size="2048x2048",
            quality="medium",
            output_format="png",
        )
    )

    assert result.base64_data == "c3ludGhldGljLWltYWdl"
    assert result.remote_url is None
    assert transport.calls == [
        (
            "https://images.example.com/v1/images/generations",
            {
                "Authorization": "Bearer test-secret-value",
                "Content-Type": "application/json",
            },
            {
                "model": "gpt-image-2",
                "prompt": "保持商品结构不变，生成俄语电商白底主图",
                "size": "2048x2048",
                "quality": "medium",
                "output_format": "png",
                "n": 1,
            },
            180,
        )
    ]


def test_provider_accepts_a_temporary_remote_url_without_treating_it_as_storage() -> None:
    provider = OpenAICompatibleImageProvider(
        base_url="https://images.example.com/v1/",
        api_key="test-secret-value",
        model="gpt-image-2",
        timeout_seconds=180,
        transport=RecordingTransport(
            {"data": [{"url": "https://temporary.example.com/result.png"}]}
        ),
    )

    result = provider.generate(
        ImageGenerationRequest(
            prompt="synthetic prompt",
            size="1024x1024",
            quality="medium",
            output_format="png",
        )
    )

    assert result.base64_data is None
    assert result.remote_url == "https://temporary.example.com/result.png"


@pytest.mark.parametrize(
    "response",
    [
        {},
        {"data": []},
        {"data": [{}]},
        {"data": "not-a-list"},
    ],
)
def test_provider_rejects_incomplete_responses(response: Mapping[str, Any]) -> None:
    provider = OpenAICompatibleImageProvider(
        base_url="https://images.example.com/v1",
        api_key="test-secret-value",
        model="gpt-image-2",
        timeout_seconds=180,
        transport=RecordingTransport(response),
    )

    with pytest.raises(ImageGenerationError) as error:
        provider.generate(
            ImageGenerationRequest(
                prompt="synthetic prompt",
                size="1024x1024",
                quality="medium",
                output_format="png",
            )
        )

    assert error.value.code == "AI_IMAGE_RESPONSE_INVALID"
    assert "test-secret-value" not in str(error.value)


def test_provider_sanitizes_transport_failures() -> None:
    provider = OpenAICompatibleImageProvider(
        base_url="https://images.example.com/v1",
        api_key="test-secret-value",
        model="gpt-image-2",
        timeout_seconds=180,
        transport=RecordingTransport(RuntimeError("Bearer test-secret-value failed")),
    )

    with pytest.raises(ImageGenerationError) as error:
        provider.generate(
            ImageGenerationRequest(
                prompt="synthetic prompt",
                size="1024x1024",
                quality="medium",
                output_format="png",
            )
        )

    assert error.value.code == "AI_IMAGE_PROVIDER_UNAVAILABLE"
    assert "test-secret-value" not in str(error.value)
