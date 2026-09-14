"""Command-line entry point."""

from __future__ import annotations

import argparse
import logging

from .config import AppConfig


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="双目视觉辅助系统")
    parser.add_argument("--headless", action="store_true", help="无窗口纯语音模式")
    parser.add_argument("--quiet", action="store_true", help="关闭语音播报")
    parser.add_argument(
        "--log-level",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        default="INFO",
        help="日志级别（默认：INFO）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    )
    try:
        from .app import StereoAssistant

        StereoAssistant(AppConfig.load(), quiet=args.quiet).run(headless=args.headless)
        return 0
    except Exception:
        logging.getLogger(__name__).exception("程序启动或运行失败")
        return 1
