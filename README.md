# 双目视觉助手

面向树莓派 5 的实时视觉辅助系统。系统使用双目摄像头计算距离，通过 YOLO
识别障碍物，并用中文语音播报目标的方向、距离和运动趋势。

## 主要能力

- 双目图像校正与 SGBM 深度估计
- 可选 WLS 视差滤波，缺失时自动回退
- YOLO 目标检测与持续跟踪
- 有界最新帧流水线，采集、深度和界面互不阻塞
- 异步 YOLO 推理，积压时主动丢弃旧帧
- 左侧、左前方、前方、右前方、右侧五级方位
- 具体距离及“靠近中 / 远离中”趋势播报
- 紧急消息抢占普通语音
- 百度、阿里云、本地 TTS 三级回退
- 高频完整播报后台预热
- 平均/P95 阶段耗时、FPS、CPU 和内存监控
- 采集与深度线程心跳看门狗
- GUI、静音、无窗口三种运行方式

## 项目结构

```text
.
├── src/stereo_assistant/       # 应用源码
│   ├── app.py                  # 实时处理主循环
│   ├── camera.py               # 双目采集与图像校正
│   ├── depth.py                # 视差和深度估计
│   ├── detection.py            # YOLO 检测适配器
│   ├── pipeline.py             # 有界多线程视觉流水线
│   ├── performance.py          # 性能采样与统计
│   ├── watchdog.py             # 工作线程心跳看门狗
│   ├── announcements.py        # 播报决策
│   ├── tts.py                  # 语音生成、缓存与播放
│   └── tools/                  # 标定和预缓存工具
├── data/calibration/           # 双目标定数据
├── models/                     # YOLO 模型
├── tests/                      # 无硬件单元测试
├── docs/                       # 架构与部署说明
├── var/tts_cache/              # 运行时语音缓存（不提交）
├── pyproject.toml              # 项目、依赖和工具配置
└── main.py                     # 兼容旧启动方式
```

## 安装

推荐使用 Raspberry Pi OS 64 位。摄像头和系统 OpenCV 使用系统软件包安装：

```bash
sudo apt update
sudo apt install -y python3-picamera2 python3-opencv python3-venv

python3 -m venv --system-site-packages .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e ".[cloud,monitoring]"
cp .env.example .env
```

如果需要 WLS 滤波且系统 OpenCV 不包含 `cv2.ximgproc`，可安装视觉扩展：

```bash
.venv/bin/pip install -e ".[vision,cloud,monitoring]"
```

然后在 `.env` 中填写至少一组 TTS 密钥。未配置云端密钥时，程序会直接尝试本地
`pyttsx3`，不会创建无效的云端客户端。

## 运行

安装后推荐使用命令入口：

```bash
stereo-assistant                 # GUI + 语音
stereo-assistant --quiet         # GUI，不播报
stereo-assistant --headless      # 无窗口，纯语音
stereo-assistant --log-level DEBUG
```

原有命令仍然兼容：

```bash
.venv/bin/python main.py --headless
```

GUI 模式按 `Q` 退出；无窗口模式按 `Ctrl+C` 退出。

## 标定

默认棋盘格为 `9×6` 个内角点、每格 `25mm`：

```bash
stereo-calibrate
stereo-calibrate --columns 9 --rows 6 --square-mm 25 --samples 20
```

标定结果默认写入 `data/calibration/stereo_calib.npz`。采集时按 `C` 保存一组有效
图像，按 `Q` 提前结束。至少需要 5 组，建议从不同距离和角度采集 15–25 组。

## 语音预缓存

```bash
stereo-prebuild-tts --dry-run
stereo-prebuild-tts
```

预缓存工具生成与实际播报格式一致的常用语句，缓存位于 `var/tts_cache/`。

## 配置

所有部署差异通过 `.env` 管理，完整示例见 `.env.example`。常用项目：

| 变量 | 默认值 | 说明 |
|---|---:|---|
| `CAMERA_BASELINE_MM` | `32.7` | 无标定文件时使用的基线 |
| `DEPTH_NUM_DISPARITIES` | `96` | 视差范围，必须是 16 的倍数 |
| `DEPTH_MIN_MM` / `DEPTH_MAX_MM` | `200` / `5000` | 有效深度范围 |
| `YOLO_CONFIDENCE` | `0.4` | 检测置信度阈值 |
| `YOLO_EVERY_N_FRAMES` | `3` | YOLO 推理间隔 |
| `YOLO_ASYNC_ENABLED` | `true` | 使用后台 YOLO 推理线程 |
| `YOLO_MAX_RESULT_AGE_SECONDS` | `1.0` | 丢弃过期检测结果 |
| `SPEECH_COOLDOWN_SECONDS` | `3` | 同一目标播报冷却时间 |
| `SPEECH_URGENT_DISTANCE_MM` | `500` | 紧急播报距离 |
| `PIPELINE_BUFFER_SIZE` | `2` | 采集和结果缓冲区长度 |
| `WATCHDOG_FAILURE_SECONDS` | `2.0` | 无心跳后停止故障流水线 |
| `PERFORMANCE_LOG_INTERVAL_FRAMES` | `30` | 性能日志输出间隔 |
| `TTS_WARMUP_ENABLED` | `true` | 启动时后台生成高频完整播报 |

路径也可通过 `MODEL_PATH`、`CALIBRATION_PATH`、`TTS_CACHE_DIR` 覆盖。

## 开发与检查

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[vision,cloud,monitoring,dev]"
.venv/bin/ruff check .
.venv/bin/python -m unittest discover -s tests
```

无需摄像头即可运行配置和播报策略测试。真实深度、模型速度与音频设备仍需在树莓派
上完成集成验证。

更多设计说明见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)，部署清单见
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)。
