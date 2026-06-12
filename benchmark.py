#!/usr/bin/env python3
"""
性能对比测试脚本
对比优化前后的性能差异
"""

import time
import subprocess
import sys


def run_benchmark(mode, duration=60):
    """运行性能测试"""
    print(f"\n{'='*60}")
    print(f"测试模式: {mode}")
    print(f"测试时长: {duration}秒")
    print(f"{'='*60}\n")

    if mode == "优化版":
        cmd = [sys.executable, "main.py", "--headless"]
    elif mode == "旧版":
        cmd = [sys.executable, "main.py", "--headless", "--legacy"]
    else:
        raise ValueError(f"未知模式: {mode}")

    print(f"运行命令: {' '.join(cmd)}")
    print("按 Ctrl+C 停止测试\n")

    start_time = time.time()
    try:
        process = subprocess.Popen(cmd)
        time.sleep(duration)
        process.terminate()
        process.wait(timeout=5)
    except KeyboardInterrupt:
        print("\n用户中断测试")
        try:
            process.terminate()
            process.wait(timeout=5)
        except:
            process.kill()
    except Exception as e:
        print(f"测试异常: {e}")
        try:
            process.kill()
        except:
            pass

    elapsed = time.time() - start_time
    print(f"\n测试完成，耗时 {elapsed:.1f}秒")


def main():
    print("""
╔════════════════════════════════════════════════════════════╗
║          双目视觉助手 - 性能对比测试                       ║
╚════════════════════════════════════════════════════════════╝

此脚本将对比优化前后的性能差异。
测试将在树莓派上运行，Windows环境下仅用于代码验证。

测试项目:
  1. 优化版（多线程流水线架构）
  2. 旧版（串行架构）

每个测试将运行60秒，并输出性能统计。
""")

    print("注意: 此脚本需要在树莓派5上运行才能获得准确结果")
    print("      Windows环境下会因缺少硬件而失败\n")

    choice = input("是否继续? (y/n): ").strip().lower()
    if choice != 'y':
        print("已取消")
        return

    # 测试优化版
    print("\n" + "="*60)
    print("第1轮: 测试优化版")
    print("="*60)
    run_benchmark("优化版", duration=60)

    print("\n等待5秒后开始下一轮测试...")
    time.sleep(5)

    # 测试旧版
    print("\n" + "="*60)
    print("第2轮: 测试旧版")
    print("="*60)
    run_benchmark("旧版", duration=60)

    print("\n" + "="*60)
    print("测试完成！")
    print("="*60)
    print("""
请查看性能日志输出，对比以下指标:
  - FPS (帧率)
  - CPU使用率
  - 各模块耗时
  - 响应延迟

预期改进:
  ✓ FPS: 12-15 → 20-25 (+50-70%)
  ✓ CPU利用率: 50% → 80-90%
  ✓ 响应延迟: 降低40-60%
  ✓ TTS首次播报延迟: 300-700ms → 50-100ms
""")


if __name__ == "__main__":
    main()
