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

# ---- SGBM 视差参数 ----
MIN_DISP = 0
NUM_DISP = 96        # 必须为16的倍数
BLOCK_SIZE = 7

# ---- 深度范围 (mm) ----
DEPTH_MIN = 200      # 0.2m 以内忽略
DEPTH_MAX = 5000     # 5m 以外忽略

# ---- YOLO ----
YOLO_CONF = 0.4           # 置信度阈值
YOLO_DETECT_EVERY_N = 3   # 每N帧跑一次YOLO（省算力，中间帧复用上次结果）

# ---- 播报 ----
COOLDOWN_SEC = 3.0        # 同物体冷却时间
MAX_ANNOUNCE_PER_FRAME = 2 # 每帧最多播报几个物体
ANNOUNCE_DISTANCE_NEAR = 1000   # <1m 播报"很近"
ANNOUNCE_DISTANCE_FAR = 3000    # >3m 播报"远处"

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

# ---- 模型文件（从原项目链接） ----
# best.pt 位于 models/best.pt
# stereo_calib.npz 可从 ~/test/ 复制过来

# ---- TTS 密钥 (从 .env 加载，可在此设置默认值) ----
BAIDU_APP_ID = os.environ.get("BAIDU_APP_ID", "")
BAIDU_API_KEY = os.environ.get("BAIDU_API_KEY", "")
BAIDU_SECRET_KEY = os.environ.get("BAIDU_SECRET_KEY", "")
ALI_ACCESS_KEY_ID = os.environ.get("ALI_ACCESS_KEY_ID", "")
ALI_ACCESS_KEY_SECRET = os.environ.get("ALI_ACCESS_KEY_SECRET", "")
ALI_APP_KEY = os.environ.get("ALI_APP_KEY", "")
ALI_REGION_ID = os.environ.get("ALI_REGION_ID", "cn-shanghai")
