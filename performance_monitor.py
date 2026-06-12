"""
性能监控模块 —— 跟踪各模块耗时、FPS、资源使用。
"""

import time
import psutil
from collections import deque
from config import PERF_MONITOR_ENABLE, PERF_LOG_INTERVAL


class PerformanceMonitor:
    def __init__(self):
        self.enabled = PERF_MONITOR_ENABLE
        if not self.enabled:
            return

        self.frame_count = 0
        self.timers = {}  # {stage_name: deque([duration, ...])}
        self.stage_start = {}
        self.fps_window = deque(maxlen=30)
        self.fps = 0
        self.last_log_frame = 0

        # 资源监控
        self.process = psutil.Process()
        self.cpu_percent = 0
        self.mem_mb = 0

    # ------------------------------------------------------------------
    def start_stage(self, stage_name):
        """开始计时某个阶段"""
        if not self.enabled:
            return
        self.stage_start[stage_name] = time.time()

    def end_stage(self, stage_name):
        """结束计时某个阶段"""
        if not self.enabled:
            return
        if stage_name not in self.stage_start:
            return

        duration = (time.time() - self.stage_start[stage_name]) * 1000  # ms
        if stage_name not in self.timers:
            self.timers[stage_name] = deque(maxlen=30)
        self.timers[stage_name].append(duration)

    # ------------------------------------------------------------------
    def frame_done(self, frame_duration):
        """标记一帧完成"""
        if not self.enabled:
            return

        self.frame_count += 1
        self.fps_window.append(frame_duration)

        if len(self.fps_window) > 0:
            avg_duration = sum(self.fps_window) / len(self.fps_window)
            self.fps = 1.0 / avg_duration if avg_duration > 0 else 0

        # 定期输出日志
        if self.frame_count % PERF_LOG_INTERVAL == 0:
            self._log_performance()

    # ------------------------------------------------------------------
    def _log_performance(self):
        """输出性能日志"""
        # 更新资源使用
        try:
            self.cpu_percent = self.process.cpu_percent(interval=0.1)
            self.mem_mb = self.process.memory_info().rss / 1024 / 1024
        except:
            pass

        # 计算各阶段平均耗时
        stage_stats = {}
        for stage, durations in self.timers.items():
            if len(durations) > 0:
                avg = sum(durations) / len(durations)
                stage_stats[stage] = avg

        # 格式化输出
        print("\n" + "=" * 60)
        print(f"[性能] 帧数: {self.frame_count}  FPS: {self.fps:.1f}")
        print(f"[资源] CPU: {self.cpu_percent:.1f}%  内存: {self.mem_mb:.0f}MB")
        print("[耗时] (ms)")
        for stage, avg_ms in sorted(stage_stats.items()):
            print(f"  {stage:20s}: {avg_ms:6.1f}")
        print("=" * 60 + "\n")

    # ------------------------------------------------------------------
    def get_stats(self):
        """获取当前性能统计"""
        if not self.enabled:
            return {}

        stats = {
            "fps": self.fps,
            "cpu_percent": self.cpu_percent,
            "mem_mb": self.mem_mb,
            "frame_count": self.frame_count,
        }

        # 各阶段平均耗时
        for stage, durations in self.timers.items():
            if len(durations) > 0:
                stats[f"{stage}_ms"] = sum(durations) / len(durations)

        return stats

    # ------------------------------------------------------------------
    def check_watchdog(self, frame_duration, timeout=0.5):
        """看门狗：检测帧处理是否超时"""
        if not self.enabled:
            return False
        if frame_duration > timeout:
            print(f"[看门狗] 警告：单帧耗时 {frame_duration*1000:.0f}ms，超过阈值 {timeout*1000:.0f}ms")
            return True
        return False
