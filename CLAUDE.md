# 双目视觉助手 (Stereo + YOLO + TTS)

树莓派 5 上的双目视觉辅助系统：双目摄像头测距 + YOLO 目标检测 + TTS 语音播报。

## 项目路径
- 项目根目录: `~/projects/yolo/dev/`
- 虚拟环境: `.venv/` (软链到 `../ourProject-tts-develop/.venv`)
- YOLO 模型: `models/best.pt`
- 标定数据: `stereo_calib.npz`

## 运行
```bash
cd ~/projects/yolo/dev
.venv/bin/python3 main.py              # 完整模式 (画面 + 语音)
.venv/bin/python3 main.py --quiet      # 仅画面
.venv/bin/python3 main.py --headless   # 无窗口纯语音
.venv/bin/python3 calibrate.py         # 标定工具
```

## 硬件
- 树莓派 5 (aarch64, Debian)
- 2× IMX219 双目摄像头 (CSI)
- 基线: ~32.7mm

## 架构
- `config.py` — 统一配置
- `stereo_camera.py` — 双目采集 + 校正
- `depth_estimator.py` — SGBM → 逐像素深度图
- `detector.py` — YOLO 检测
- `tts_engine.py` — TTS 播报 (百度→阿里→本地)
- `main.py` — 主程序
- `calibrate.py` — 标定工具

## 依赖 (已在 .venv 中)
torch, ultralytics, opencv-python, picamera2, numpy, pygame, pyttsx3, baidu-aip
