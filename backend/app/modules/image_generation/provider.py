from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class ImageGenerationError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class ImageGenerationRequest:
    prompt: str
    size: str
    quality: str
    output_format: str


@dataclass(frozen=True, slots=True)
class ImageGenerationResult:
    base64_data: str | None
    remote_url: str | None


class JsonTransport(Protocol):
    def post_json(
        self,
        *,
        url: str,
        headers: dict[str, str],
        payload: dict[str, object],
        timeout_seconds: float,
    ) -> Mapping[str, Any]: ...


class UrllibJsonTransport:
    def post_json(
        self,
        *,
        url: str,
        headers: dict[str, str],
        payload: dict[str, object],
        timeout_seconds: float,
    ) -> Mapping[str, Any]:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        request = Request(url=url, data=body, headers=headers, method="POST")
        try:
            with urlopen(request, timeout=timeout_seconds) as response:  # noqa: S310
                decoded = json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            if error.code == 402:
                code = "AI_IMAGE_BALANCE_INSUFFICIENT"
            elif error.code in {408, 504}:
                code = "AI_IMAGE_PROVIDER_TIMEOUT"
            elif error.code == 429:
                code = "AI_IMAGE_PROVIDER_RATE_LIMITED"
            else:
                code = "AI_IMAGE_PROVIDER_UNAVAILABLE"
            raise ImageGenerationError(code) from error
        except TimeoutError as error:
            raise ImageGenerationError("AI_IMAGE_PROVIDER_TIMEOUT") from error
        except (URLError, OSError, ValueError) as error:
            raise ImageGenerationError("AI_IMAGE_PROVIDER_UNAVAILABLE") from error
        if not isinstance(decoded, dict):
            raise ImageGenerationError("AI_IMAGE_RESPONSE_INVALID")
        return decoded


class OpenAICompatibleImageProvider:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        transport: JsonTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._transport = transport or UrllibJsonTransport()

    def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        payload: dict[str, object] = {
            "model": self._model,
            "prompt": request.prompt,
            "size": request.size,
            "quality": request.quality,
            "output_format": request.output_format,
            "n": 1,
        }
        try:
            response = self._transport.post_json(
                url=f"{self._base_url}/images/generations",
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                payload=payload,
                timeout_seconds=self._timeout_seconds,
            )
        except ImageGenerationError:
            raise
        except Exception as error:
            raise ImageGenerationError("AI_IMAGE_PROVIDER_UNAVAILABLE") from error
        return _parse_response(response)


def _parse_response(response: Mapping[str, Any]) -> ImageGenerationResult:
    data = response.get("data")
    if not isinstance(data, list) or not data or not isinstance(data[0], dict):
        raise ImageGenerationError("AI_IMAGE_RESPONSE_INVALID")
    item = data[0]
    base64_data = item.get("b64_json")
    remote_url = item.get("url")
    if not isinstance(base64_data, str) or not base64_data:
        base64_data = None
    if not isinstance(remote_url, str) or not remote_url.startswith("https://"):
        remote_url = None
    if base64_data is None and remote_url is None:
        raise ImageGenerationError("AI_IMAGE_RESPONSE_INVALID")
    return ImageGenerationResult(base64_data=base64_data, remote_url=remote_url)
