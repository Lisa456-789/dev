"""Typed application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DANGER_CLASSES: Mapping[str, str] = {
    "person": "行人",
    "car": "汽车",
    "motorcycle": "摩托车",
    "bicycle": "自行车",
    "bus": "公交车",
    "truck": "卡车",
    "dog": "狗",
    "cat": "猫",
    "chair": "椅子",
    "bench": "长椅",
    "fire hydrant": "消防栓",
}

DEFAULT_TTS_WARMUP_PHRASES = (
    "前方行人，约50厘米",
    "前方行人，约1米",
    "前方行人，约2米",
    "左前方行人，约1米",
    "右前方行人，约1米",
    "前方汽车，约1米",
    "前方汽车，约2米",
    "前方自行车，约1米",
    "前方摩托车，约1米",
    "前方椅子，约1米",
    "前方行人靠近中，约1米",
)


def _load_env_file(path: Path) -> None:
    """Load simple KEY=VALUE pairs without overriding process variables."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def _path_env(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value).expanduser().resolve() if value else default


def _int_env(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def _float_env(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _bool_env(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} 必须是 true/false 或 1/0")


@dataclass(frozen=True)
class PathsConfig:
    project_root: Path = PROJECT_ROOT
    model: Path = PROJECT_ROOT / "models" / "best.pt"
    calibration: Path = PROJECT_ROOT / "data" / "calibration" / "stereo_calib.npz"
    tts_cache: Path = PROJECT_ROOT / "var" / "tts_cache"


@dataclass(frozen=True)
class CameraConfig:
    width: int = 640
    height: int = 480
    left_index: int = 0
    right_index: int = 1
    baseline_mm: float = 32.7
    fallback_focal_px: float = 520.0
    warmup_seconds: float = 1.0

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("相机分辨率必须大于 0")
        if self.left_index == self.right_index:
            raise ValueError("左右摄像头索引不能相同")
        if self.baseline_mm <= 0 or self.fallback_focal_px <= 0:
            raise ValueError("相机基线和焦距必须大于 0")


@dataclass(frozen=True)
class DepthConfig:
    min_disparity: int = 0
    num_disparities: int = 96
    block_size: int = 7
    min_depth_mm: float = 200.0
    max_depth_mm: float = 5000.0
    use_wls: bool = True

    def __post_init__(self) -> None:
        if self.num_disparities <= 0 or self.num_disparities % 16:
            raise ValueError("num_disparities 必须是大于 0 的 16 倍数")
        if self.block_size < 3 or self.block_size % 2 == 0:
            raise ValueError("block_size 必须是大于等于 3 的奇数")
        if self.min_depth_mm <= 0 or self.max_depth_mm <= self.min_depth_mm:
            raise ValueError("深度范围配置无效")


@dataclass(frozen=True)
class DetectionConfig:
    confidence: float = 0.4
    every_n_frames: int = 3
    image_size: int = 640
    async_enabled: bool = True
    queue_size: int = 2
    max_result_age_seconds: float = 1.0
    classes: Mapping[str, str] = field(default_factory=lambda: dict(DANGER_CLASSES))

    def __post_init__(self) -> None:
        if not 0.0 < self.confidence <= 1.0:
            raise ValueError("confidence 必须在 (0, 1] 范围内")
        if self.every_n_frames < 1:
            raise ValueError("every_n_frames 必须大于等于 1")
        if self.image_size <= 0 or self.queue_size < 1:
            raise ValueError("YOLO 图像尺寸和队列长度必须大于 0")
        if self.max_result_age_seconds <= 0:
            raise ValueError("YOLO 结果有效期必须大于 0")


@dataclass(frozen=True)
class SpeechConfig:
    cooldown_seconds: float = 3.0
    max_normal_per_cycle: int = 2
    urgent_distance_mm: float = 500.0
    history_seconds: float = 2.0
    trend_ratio: float = 0.30
    urgent_classes: frozenset[str] = frozenset(
        {"person", "car", "motorcycle", "bicycle"}
    )

    def __post_init__(self) -> None:
        if self.cooldown_seconds < 0 or self.history_seconds <= 0:
            raise ValueError("播报冷却时间不能为负，趋势窗口必须大于 0")
        if self.max_normal_per_cycle < 1 or self.urgent_distance_mm <= 0:
            raise ValueError("播报数量和紧急距离必须大于 0")
        if not 0 < self.trend_ratio < 1:
            raise ValueError("趋势比例必须在 (0, 1) 范围内")


@dataclass(frozen=True)
class CloudTTSConfig:
    baidu_app_id: str = ""
    baidu_api_key: str = ""
    baidu_secret_key: str = ""
    ali_access_key_id: str = ""
    ali_access_key_secret: str = ""
    ali_app_key: str = ""
    ali_region_id: str = "cn-shanghai"


@dataclass(frozen=True)
class TTSConfig:
    warmup_enabled: bool = True
    warmup_delay_seconds: float = 0.05
    warmup_phrases: tuple[str, ...] = DEFAULT_TTS_WARMUP_PHRASES

    def __post_init__(self) -> None:
        if self.warmup_delay_seconds < 0:
            raise ValueError("TTS 预热间隔不能为负")


@dataclass(frozen=True)
class PipelineConfig:
    buffer_size: int = 2
    result_timeout_seconds: float = 0.5
    shutdown_timeout_seconds: float = 1.5
    watchdog_enabled: bool = True
    watchdog_warning_seconds: float = 0.5
    watchdog_failure_seconds: float = 2.0
    watchdog_poll_seconds: float = 0.1

    def __post_init__(self) -> None:
        if self.buffer_size < 1:
            raise ValueError("流水线缓冲区必须大于 0")
        if self.result_timeout_seconds <= 0 or self.shutdown_timeout_seconds <= 0:
            raise ValueError("流水线超时必须大于 0")
        if not 0 < self.watchdog_warning_seconds < self.watchdog_failure_seconds:
            raise ValueError("看门狗告警时间必须小于故障时间")
        if self.watchdog_poll_seconds <= 0:
            raise ValueError("看门狗检查间隔必须大于 0")


@dataclass(frozen=True)
class MonitoringConfig:
    enabled: bool = True
    log_interval_frames: int = 30
    sample_window: int = 60

    def __post_init__(self) -> None:
        if self.log_interval_frames < 1 or self.sample_window < 2:
            raise ValueError("性能日志间隔必须大于 0，采样窗口至少为 2")


@dataclass(frozen=True)
class AppConfig:
    paths: PathsConfig
    camera: CameraConfig
    depth: DepthConfig
    detection: DetectionConfig
    speech: SpeechConfig
    cloud_tts: CloudTTSConfig
    tts: TTSConfig
    pipeline: PipelineConfig
    monitoring: MonitoringConfig

    @classmethod
    def load(cls, env_file: Path | None = None) -> "AppConfig":
        _load_env_file(env_file or PROJECT_ROOT / ".env")

        paths = PathsConfig(
            model=_path_env("MODEL_PATH", PROJECT_ROOT / "models" / "best.pt"),
            calibration=_path_env(
                "CALIBRATION_PATH",
                PROJECT_ROOT / "data" / "calibration" / "stereo_calib.npz",
            ),
            tts_cache=_path_env("TTS_CACHE_DIR", PROJECT_ROOT / "var" / "tts_cache"),
        )
        camera = CameraConfig(
            width=_int_env("FRAME_WIDTH", 640),
            height=_int_env("FRAME_HEIGHT", 480),
            left_index=_int_env("CAMERA_LEFT", 0),
            right_index=_int_env("CAMERA_RIGHT", 1),
            baseline_mm=_float_env("CAMERA_BASELINE_MM", 32.7),
            fallback_focal_px=_float_env("CAMERA_FOCAL_PX", 520.0),
        )
        depth = DepthConfig(
            min_disparity=_int_env("DEPTH_MIN_DISPARITY", 0),
            num_disparities=_int_env("DEPTH_NUM_DISPARITIES", 96),
            block_size=_int_env("DEPTH_BLOCK_SIZE", 7),
            min_depth_mm=_float_env("DEPTH_MIN_MM", 200.0),
            max_depth_mm=_float_env("DEPTH_MAX_MM", 5000.0),
            use_wls=_bool_env("DEPTH_USE_WLS", True),
        )
        detection = DetectionConfig(
            confidence=_float_env("YOLO_CONFIDENCE", 0.4),
            every_n_frames=_int_env("YOLO_EVERY_N_FRAMES", 3),
            image_size=_int_env("YOLO_IMAGE_SIZE", 640),
            async_enabled=_bool_env("YOLO_ASYNC_ENABLED", True),
            queue_size=_int_env("YOLO_QUEUE_SIZE", 2),
            max_result_age_seconds=_float_env("YOLO_MAX_RESULT_AGE_SECONDS", 1.0),
        )
        speech = SpeechConfig(
            cooldown_seconds=_float_env("SPEECH_COOLDOWN_SECONDS", 3.0),
            max_normal_per_cycle=_int_env("SPEECH_MAX_NORMAL", 2),
            urgent_distance_mm=_float_env("SPEECH_URGENT_DISTANCE_MM", 500.0),
        )
        cloud_tts = CloudTTSConfig(
            baidu_app_id=os.environ.get("BAIDU_APP_ID", ""),
            baidu_api_key=os.environ.get("BAIDU_API_KEY", ""),
            baidu_secret_key=os.environ.get("BAIDU_SECRET_KEY", ""),
            ali_access_key_id=os.environ.get("ALI_ACCESS_KEY_ID", ""),
            ali_access_key_secret=os.environ.get("ALI_ACCESS_KEY_SECRET", ""),
            ali_app_key=os.environ.get("ALI_APP_KEY", ""),
            ali_region_id=os.environ.get("ALI_REGION_ID", "cn-shanghai"),
        )
        warmup_value = os.environ.get("TTS_WARMUP_PHRASES", "")
        warmup_phrases = (
            tuple(item.strip() for item in warmup_value.split("|") if item.strip())
            if warmup_value
            else DEFAULT_TTS_WARMUP_PHRASES
        )
        tts = TTSConfig(
            warmup_enabled=_bool_env("TTS_WARMUP_ENABLED", True),
            warmup_delay_seconds=_float_env("TTS_WARMUP_DELAY_SECONDS", 0.05),
            warmup_phrases=warmup_phrases,
        )
        pipeline = PipelineConfig(
            buffer_size=_int_env("PIPELINE_BUFFER_SIZE", 2),
            result_timeout_seconds=_float_env("PIPELINE_RESULT_TIMEOUT_SECONDS", 0.5),
            shutdown_timeout_seconds=_float_env("PIPELINE_SHUTDOWN_TIMEOUT_SECONDS", 1.5),
            watchdog_enabled=_bool_env("WATCHDOG_ENABLED", True),
            watchdog_warning_seconds=_float_env("WATCHDOG_WARNING_SECONDS", 0.5),
            watchdog_failure_seconds=_float_env("WATCHDOG_FAILURE_SECONDS", 2.0),
            watchdog_poll_seconds=_float_env("WATCHDOG_POLL_SECONDS", 0.1),
        )
        monitoring = MonitoringConfig(
            enabled=_bool_env("PERFORMANCE_MONITOR_ENABLED", True),
            log_interval_frames=_int_env("PERFORMANCE_LOG_INTERVAL_FRAMES", 30),
            sample_window=_int_env("PERFORMANCE_SAMPLE_WINDOW", 60),
        )
        return cls(
            paths=paths,
            camera=camera,
            depth=depth,
            detection=detection,
            speech=speech,
            cloud_tts=cloud_tts,
            tts=tts,
            pipeline=pipeline,
            monitoring=monitoring,
        )
