from __future__ import annotations

import argparse
from collections.abc import Sequence

from app.core.config import get_settings
from app.core.container import build_container
from app.modules.storage.cleanup import MAX_CLEANUP_BATCH_SIZE, UploadCleanupService


def _bounded_batch_size(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("batch-size 必须是整数") from error
    if not 1 <= parsed <= MAX_CLEANUP_BATCH_SIZE:
        raise argparse.ArgumentTypeError(
            f"batch-size 必须在 1 到 {MAX_CLEANUP_BATCH_SIZE} 之间"
        )
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="执行一次有界的未确认对象精确清理")
    parser.add_argument(
        "--batch-size",
        type=_bounded_batch_size,
        default=MAX_CLEANUP_BATCH_SIZE,
        help=f"本次最多处理的项目数（1-{MAX_CLEANUP_BATCH_SIZE}，默认 100）",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    container = build_container(get_settings())
    binding = container.session_factory.kw.get("bind")
    try:
        result = UploadCleanupService(
            session_factory=container.session_factory,
            storage=container.object_storage,
        ).run_once(batch_size=arguments.batch_size)
    finally:
        if binding is not None:
            binding.dispose()
    print(
        "清理批次完成："
        f"选中 {result.selected}，清理 {result.cleaned}，失败 {result.failed}，"
        f"耗尽 {result.exhausted}，结果写入失败 {result.result_write_failed}。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
