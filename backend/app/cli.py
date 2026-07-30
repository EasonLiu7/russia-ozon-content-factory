from __future__ import annotations

import argparse
import getpass
from collections.abc import Sequence

from app.core.config import get_settings
from app.core.database import create_engine_from_settings, create_session_factory
from app.core.security import PasswordService
from app.modules.accounts.repository import AccountRepository
from app.modules.accounts.service import (
    AccountAlreadyInitialized,
    AuthenticationFailed,
    BootstrapService,
)
from app.modules.audit.service import AuditService


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="俄罗斯 Ozon 商品内容工厂账号管理")
    commands = parser.add_subparsers(dest="command", required=True)
    create_owner = commands.add_parser("create-owner")
    create_owner.add_argument("--email", required=True)
    create_owner.add_argument("--allow-existing", action="store_true")
    reset_password = commands.add_parser("reset-password")
    reset_password.add_argument("--email", required=True)
    create_ops_admin = commands.add_parser("create-ops-admin")
    create_ops_admin.add_argument("--email", required=True)
    return parser


def read_confirmed_password() -> str:
    first = getpass.getpass("请输入密码：")
    second = getpass.getpass("请再次输入密码：")
    if first != second:
        raise SystemExit("两次密码不一致")
    return first


def account_already_initialized_exit_code(arguments: argparse.Namespace) -> int:
    return (
        0
        if arguments.command == "create-owner"
        and bool(getattr(arguments, "allow_existing", False))
        else 1
    )


def main(argv: Sequence[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    password = read_confirmed_password()
    settings = get_settings()
    engine = create_engine_from_settings(settings)
    session_factory = create_session_factory(engine)
    try:
        with session_factory.begin() as session:
            service = BootstrapService(
                session=session,
                account_repository=AccountRepository(session),
                password_service=PasswordService(),
                audit_service=AuditService(),
            )
            if arguments.command == "create-owner":
                service.create_owner(email=arguments.email, password=password)
            elif arguments.command == "create-ops-admin":
                service.ensure_ops_admin(email=arguments.email, password=password)
            else:
                service.reset_password(email=arguments.email, password=password)
    except AccountAlreadyInitialized:
        print("主管理账号已初始化，未创建第二个账号。")
        return account_already_initialized_exit_code(arguments)
    except AuthenticationFailed:
        print("账号验证失败，未修改密码。")
        return 1
    finally:
        engine.dispose()

    if arguments.command == "create-owner":
        print("主管理账号初始化完成。")
    elif arguments.command == "create-ops-admin":
        print("OPS 管理账号初始化完成。")
    else:
        print("密码重置完成，旧会话已失效。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
