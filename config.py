"""
统一配置 —— 所有可调参数集中管理。
"""

import os

# ---- 路径 ----
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 加载 .env（如有）
_env = os.path.join(BASE_DIR, ".env")
if os.path.exists(_env):
    with open(_env) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())
MODEL_PATH = os.path.join(BASE_DIR, "models", "best.pt")
CALIB_PATH = os.path.join(BASE_DIR, "stereo_calib.npz")
TTS_CACHE_DIR = os.path.join(BASE_DIR, "tts_cache")

# ---- 摄像头 ----
FRAME_W, FRAME_H = 640, 480
CAM_LEFT = 0
CAM_RIGHT = 1
BASELINE_MM = 32.7   # 双目基线（硬件实测值）
CAM_INIT_RETRY = 3   # 相机初始化失败重试次数
CAM_INIT_RETRY_DELAY = 1.0  # 重试间隔(秒)

# ---- SGBM 视差参数 ----
MIN_DISP = 0
NUM_DISP = 96        # 必须为16的倍数
BLOCK_SIZE = 7
# WLS滤波器参数（优化后）
WLS_LAMBDA = 6000    # 降低以保留更多边缘细节（原8000）
WLS_SIGMA = 1.2      # 降低以减少过度平滑（原1.5）
# ROI深度计算优化
DEPTH_ROI_EXPAND = 0.2  # 检测框扩展比例（±20%）
DEPTH_USE_ROI = True    # 是否启用ROI优化（仅计算检测框区域深度）

# ---- 深度范围 (mm) ----
DEPTH_MIN = 200      # 0.2m 以内忽略
DEPTH_MAX = 5000     # 5m 以外忽略
# 时间滤波参数
DEPTH_TEMPORAL_ALPHA = 0.3  # 指数移动平均系数（0-1，越小越平滑）
DEPTH_TEMPORAL_ENABLE = True

# ---- YOLO ----
YOLO_CONF = 0.4           # 置信度阈值
YOLO_DETECT_EVERY_N = 3   # 每N帧跑一次YOLO（省算力，中间帧复用上次结果）
YOLO_ASYNC = True         # 异步推理（多线程）
YOLO_IMGSZ = 640          # 推理分辨率

# ---- 播报 ----
COOLDOWN_SEC = 3.0        # 同物体冷却时间
MAX_ANNOUNCE_PER_FRAME = 2 # 每帧最多播报几个物体
ANNOUNCE_DISTANCE_NEAR = 1000   # <1m 播报"很近"
ANNOUNCE_DISTANCE_FAR = 3000    # >3m 播报"远处"
# TTS语速优化（针对盲人用户）
TTS_BAIDU_SPEED = 6       # 百度TTS语速 1-9（提升至6）
TTS_ALI_SPEED = 1         # 阿里TTS语速 -500~500（提升至1）
TTS_WARMUP_ENABLE = True  # 启动预热
TTS_QUEUE_MAX_SIZE = 10   # 队列最大长度（防止堆积）

# ---- 危险物体 ----
DANGER_CLASSES = {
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

# 需要保守距离估计的物体（使用更近的分位数）
CONSERVATIVE_CLASSES = {"person", "car", "motorcycle", "bicycle", "bus", "truck"}

# ---- 多线程配置 ----
USE_MULTITHREADING = True  # 启用多线程流水线
PIPELINE_BUFFER_SIZE = 2   # 流水线缓冲区大小
FRAME_TIMEOUT_SEC = 0.5    # 单帧处理超时（看门狗）
WATCHDOG_ENABLE = True     # 启用看门狗

# ---- 性能监控 ----
PERF_MONITOR_ENABLE = True  # 启用性能监控
PERF_LOG_INTERVAL = 30      # 性能日志输出间隔(帧)

# ---- 模型文件（从原项目链接） ----
# best.pt 位于 models/best.pt
# stereo_calib.npz 可从 ~/test/ 复制过来

# ---- TTS 密钥 (从 .env 加载，可在此设置默认值) ----
BAIDU_APP_ID = os.environ.get("BAIDU_APP_ID", "").strip()
BAIDU_API_KEY = os.environ.get("BAIDU_API_KEY", "").strip()
BAIDU_SECRET_KEY = os.environ.get("BAIDU_SECRET_KEY", "").strip()
ALI_ACCESS_KEY_ID = os.environ.get("ALI_ACCESS_KEY_ID", "").strip()
ALI_ACCESS_KEY_SECRET = os.environ.get("ALI_ACCESS_KEY_SECRET", "").strip()
ALI_APP_KEY = os.environ.get("ALI_APP_KEY", "").strip()
ALI_REGION_ID = os.environ.get("ALI_REGION_ID", "cn-shanghai").strip()

# 验证：空凭证会在TTS初始化时报警，但不阻止启动（可用本地TTS）
_tts_baidu_available = bool(BAIDU_APP_ID and BAIDU_API_KEY and BAIDU_SECRET_KEY)
_tts_ali_available = bool(ALI_ACCESS_KEY_ID and ALI_ACCESS_KEY_SECRET and ALI_APP_KEY)

# TTS预热词汇（高频播报内容）
TTS_WARMUP_PHRASES = [
    "左侧", "左前方", "前方", "右前方", "右侧",
    "行人", "汽车", "自行车", "摩托车",
    "靠近中", "远离中",
    "约50厘米", "约1米", "约2米", "约3米",
]
