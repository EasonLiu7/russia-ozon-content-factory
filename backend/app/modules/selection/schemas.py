from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class SelectionProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=160)
    target_market: str = Field(default="RU", min_length=2, max_length=80)
    target_platform: str = Field(default="OZON", min_length=2, max_length=40)
    presets: list[str] = Field(default_factory=list, max_length=40)
    conditions: dict[str, object] = Field(default_factory=dict)
    gates: dict[str, object] = Field(default_factory=dict)


class SelectionProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    expected_row_version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    target_market: str | None = Field(default=None, min_length=2, max_length=80)
    target_platform: str | None = Field(default=None, min_length=2, max_length=40)
    presets: list[str] | None = Field(default=None, max_length=40)
    conditions: dict[str, object] | None = None
    gates: dict[str, object] | None = None
    status: str | None = Field(default=None, pattern="^(ACTIVE|ARCHIVED)$")


class SelectionResultClaim(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_code: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=300)
    expected_row_version: int = Field(ge=1)
