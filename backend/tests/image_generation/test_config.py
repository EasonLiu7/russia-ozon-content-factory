from pydantic import ValidationError
import pytest

from app.core.config import Settings


def test_ai_image_provider_is_disabled_and_uses_gpt_image_2_by_default() -> None:
    settings = Settings(_env_file=None)

    assert settings.ai_image_enabled is False
    assert settings.ai_image_model == "gpt-image-2"
    assert settings.ai_image_base_url == ""
    assert settings.ai_image_api_key.get_secret_value() == ""
    assert settings.ai_image_timeout_seconds == 180


def test_enabling_ai_image_requires_https_base_url_and_secret() -> None:
    with pytest.raises(ValidationError, match="AI image provider"):
        Settings(
            _env_file=None,
            ai_image_enabled=True,
            ai_image_base_url="http://images.example.com/v1",
            ai_image_api_key="secret",
        )

    with pytest.raises(ValidationError, match="AI image provider"):
        Settings(
            _env_file=None,
            ai_image_enabled=True,
            ai_image_base_url="https://images.example.com/v1",
            ai_image_api_key="",
        )


def test_ai_image_secret_is_masked_in_settings_representation() -> None:
    settings = Settings(
        _env_file=None,
        ai_image_api_key="test-secret-value",
    )

    assert "test-secret-value" not in repr(settings)
