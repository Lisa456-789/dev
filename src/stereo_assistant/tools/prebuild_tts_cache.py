"""Pre-generate common speech messages."""

from __future__ import annotations

import argparse
import logging

from ..announcements import distance_word
from ..config import AppConfig
from ..tts import AudioSynthesizer


DIRECTIONS = ("左侧", "左前方", "前方", "右前方", "右侧")
DISTANCES_MM = (300, 500, 800, 1000, 1500, 2000, 3500)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="预生成常用 TTS 播报缓存")
    parser.add_argument("--dry-run", action="store_true", help="只预览，不调用云端 API")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
    config = AppConfig.load()
    synthesizer = AudioSynthesizer(config.cloud_tts, config.paths.tts_cache)
    messages = [
        f"{direction}{object_name}，{distance_word(distance)}"
        for direction in DIRECTIONS
        for distance in DISTANCES_MM
        for object_name in config.detection.classes.values()
    ]
    missing = [text for text in messages if synthesizer.cached_path(text) is None]
    print(
        f"总计 {len(messages)} 条，已缓存 {len(messages) - len(missing)} 条，"
        f"待生成 {len(missing)} 条"
    )

    if args.dry_run:
        for text in missing[:10]:
            print(f"- {text}")
        if len(missing) > 10:
            print(f"… 其余 {len(missing) - 10} 条")
        return 0
    if not synthesizer.available_providers:
        print("未配置可用的云端 TTS，请先填写 .env")
        return 1

    success = 0
    for index, text in enumerate(missing, 1):
        if synthesizer.synthesize(text) is not None:
            success += 1
        if index % 10 == 0 or index == len(missing):
            print(f"进度 {index}/{len(missing)}，成功 {success}")
    return 0 if success == len(missing) else 1


if __name__ == "__main__":
    raise SystemExit(main())
