from __future__ import annotations

import pytest

from app.cli import account_already_initialized_exit_code, build_parser


def test_create_owner_requires_explicit_allow_existing_for_idempotent_deploy() -> None:
    parser = build_parser()

    ordinary = parser.parse_args(["create-owner", "--email", "owner@example.com"])
    idempotent = parser.parse_args(
        ["create-owner", "--email", "owner@example.com", "--allow-existing"]
    )

    assert account_already_initialized_exit_code(ordinary) == 1
    assert account_already_initialized_exit_code(idempotent) == 0


def test_reset_password_cannot_enable_allow_existing() -> None:
    parser = build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(
            ["reset-password", "--email", "owner@example.com", "--allow-existing"]
        )
