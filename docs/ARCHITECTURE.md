# 架构说明

## 实时数据流

```text
双目 IMX219
    │
    ▼
StereoCamera ── 校正后的左右图、灰度图
    │
    ├──► DepthEstimator ── 视差图、深度图
    │
    └──► YOLODetector ── 检测框、类别、track_id
                    │
                    ▼
               Observation ── 检测结果 + 单次计算的距离
                    │
          ┌─────────┴─────────┐
          ▼                   ▼
  AnnouncementPlanner   GUI Dashboard
          │
          ▼
      TTSEngine ── 缓存播放 / 后台生成 / 本地回退
```

## 模块边界

- `camera.py` 只负责设备生命周期、采集和校正。
- `depth.py` 只负责视差与距离，不感知目标类别。
- `detection.py` 隔离 Ultralytics API，向应用返回内部 `Detection`。
- `announcements.py` 不依赖 OpenCV、Torch 或硬件，因此可快速单元测试。
- `tts.py` 将语音合成与播放分离；缓存未命中时在线生成不会阻塞播放队列。
- `app.py` 只做编排，并确保每个检测框的距离每帧只计算一次。

## 线程模型

主线程执行摄像头采集、深度计算、YOLO 推理和 GUI。TTS 使用一个播放线程和最多
两个生成线程。优先级 `0` 的消息会停止当前播放器，并排到普通消息之前。

## 回退策略

1. 有有效标定文件时使用真实焦距、基线和校正映射。
2. 标定缺失或损坏时使用 `.env` 中的估算焦距与基线。
3. 有 `cv2.ximgproc` 时启用 WLS，否则使用原始 SGBM。
4. TTS 依次尝试已有缓存、百度、阿里云、本地 `pyttsx3`。

## 运行时数据

- 模型属于版本化资源，存放在 `models/`。
- 标定数据属于设备数据，存放在 `data/calibration/`。
- 可再生成的音频缓存属于运行时数据，存放在 `var/tts_cache/` 且不提交。
- 密钥只放在被忽略的 `.env`，`.env.example` 只保存字段模板。
