import pytest

from app.cli import build_parser, read_confirmed_password


def test_create_owner_command_has_no_password_argument() -> None:
    parser = build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(["create-owner", "--email", "owner@example.com", "--password", "secret"])


def test_reset_password_command_has_no_password_argument() -> None:
    parser = build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(["reset-password", "--email", "owner@example.com", "--password", "secret"])


def test_create_ops_admin_command_reads_password_only_from_stdin() -> None:
    parser = build_parser()

    parsed = parser.parse_args(["create-ops-admin", "--email", "ops@yesri.fun"])

    assert parsed.command == "create-ops-admin"
    with pytest.raises(SystemExit):
        parser.parse_args(
            [
                "create-ops-admin",
                "--email",
                "ops@yesri.fun",
                "--password",
                "TestOpsPassword12",
            ]
        )


def test_confirmed_password_is_read_only_from_getpass(monkeypatch: pytest.MonkeyPatch) -> None:
    prompts: list[str] = []

    def fake_getpass(prompt: str) -> str:
        prompts.append(prompt)
        return "足够长的主管理账号口令 2026"

    monkeypatch.setattr("app.cli.getpass.getpass", fake_getpass)

    assert read_confirmed_password() == "足够长的主管理账号口令 2026"
    assert prompts == ["请输入密码：", "请再次输入密码："]


def test_mismatched_password_confirmation_exits(monkeypatch: pytest.MonkeyPatch) -> None:
    values = iter(["足够长的主管理账号口令 2026", "另一个足够长的安全口令 2026"])
    monkeypatch.setattr("app.cli.getpass.getpass", lambda _prompt: next(values))

    with pytest.raises(SystemExit, match="两次密码不一致"):
        read_confirmed_password()
