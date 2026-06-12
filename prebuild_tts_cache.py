#!/usr/bin/env python3
"""
预生成 TTS 音频缓存脚本。
在设备空闲时运行一次，可消除首次播报的在线生成延迟，实现零延迟播报。

运行:
    python3 prebuild_tts_cache.py          # 生成全部缓存
    python3 prebuild_tts_cache.py --dry-run # 仅统计数量，不实际调用API
"""

import argparse
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import DANGER_CLASSES, TTS_CACHE_DIR
from tts_engine import baidu_client

# ---- 组合定义 ----
DIRECTIONS = ["左侧", "左前方", "前方", "右前方", "右侧"]
DISTANCES = ["约30厘米", "约50厘米", "约80厘米", "约1米", "约1.5米", "约2米", "远处"]
OBJECTS = list(DANGER_CLASSES.values())


def generate_all(dry_run=False):
    os.makedirs(TTS_CACHE_DIR, exist_ok=True)

    tasks = []
    for direction in DIRECTIONS:
        for distance in DISTANCES:
            for obj in OBJECTS:
                text = f"{direction}{distance}{obj}"
                h = hashlib.md5(text.encode()).hexdigest()
                cache_path = os.path.join(TTS_CACHE_DIR, f"baidu_{h}.mp3")
                if not os.path.exists(cache_path):
                    tasks.append((text, cache_path))

    print(f"[预缓存] 总组合数: {len(DIRECTIONS) * len(DISTANCES) * len(OBJECTS)}")
    print(f"[预缓存] 已有缓存: {len(DIRECTIONS) * len(DISTANCES) * len(OBJECTS) - len(tasks)}")
    print(f"[预缓存] 待生成:   {len(tasks)}")

    if dry_run:
        print("[预缓存] --dry-run 模式，不调用 API")
        for text, _ in tasks[:10]:
            print(f"  - {text}")
        if len(tasks) > 10:
            print(f"  ... 共 {len(tasks)} 条")
        return

    if not tasks:
        print("[预缓存] 所有音频已缓存，无需生成。")
        return

    success = 0
    fail = 0
    for i, (text, cache_path) in enumerate(tasks, 1):
        try:
            result = baidu_client.synthesis(
                text, "zh", 1,
                {"vol": 5, "per": 0, "spd": 5, "pit": 5}
            )
            if isinstance(result, dict):
                print(f"[{i}/{len(tasks)}] 失败: {text} -> {result}")
                fail += 1
            else:
                with open(cache_path, "wb") as f:
                    f.write(result)
                success += 1
                if i % 10 == 0 or i == len(tasks):
                    print(f"[{i}/{len(tasks)}] 已生成 {success} 条...")
        except Exception as e:
            print(f"[{i}/{len(tasks)}] 异常: {text} -> {e}")
            fail += 1

    print(f"\n[预缓存] 完成: 成功 {success} 条, 失败 {fail} 条")
    print(f"[预缓存] 缓存目录: {TTS_CACHE_DIR}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="预生成 TTS 音频缓存")
    parser.add_argument("--dry-run", action="store_true", help="仅统计，不调用 API")
    args = parser.parse_args()
    generate_all(dry_run=args.dry_run)
