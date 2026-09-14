# 架构说明

## 实时数据流

```text
双目 IMX219
    │ camera-capture 线程
    ▼
LatestQueue<FramePacket> ── 队列满时丢弃最旧帧
    │
    ├──────────────► yolo-inference 线程 ── DetectionBatch + 帧号
    │ depth-processing 线程                 │
    ▼                                      │
DepthEstimator ◄────────────────────────────┘
    │
    ▼
LatestQueue<ProcessedFrame> ── 深度 + 有时效的检测结果
    │
    ├──► AnnouncementPlanner ──► TTSEngine
    └──► GUI Dashboard
```

## 模块边界

- `camera.py` 只负责设备生命周期、采集和校正。
- `depth.py` 只负责视差与距离，不感知目标类别。
- `detection.py` 隔离 Ultralytics API，向应用返回内部 `Detection`。
- `pipeline.py` 管理采集、深度和异步检测线程，只保留最新帧以限制延迟。
- `performance.py` 以线程安全方式统计平均/P95 耗时、吞吐率和进程资源。
- `watchdog.py` 监控采集和深度心跳；持续卡死会让流水线明确失败并退出。
- `announcements.py` 不依赖 OpenCV、Torch 或硬件，因此可快速单元测试。
- `tts.py` 将语音合成与播放分离；缓存未命中时在线生成不会阻塞播放队列。
- `app.py` 只做编排，并确保每个检测框的距离每帧只计算一次。

## 线程模型

采集、深度和 YOLO 分别运行在独立线程中，主线程只负责结果消费、播报决策与 GUI。
所有跨线程队列都有界，并采用“保留最新、丢弃最旧”策略，避免处理陈旧画面。GUI
模式发布深度图时会复制可复用缓冲区，避免下一帧计算与界面读取发生数据竞争。

TTS 使用一个播放线程、最多两个按需生成线程和一个预热调度线程。预热一次只占用
一个生成任务，因此实时播报仍有生成槽位；优先级 `0` 的消息会停止当前播放器。

## 健康与性能

- 每个阶段维护固定长度样本，不会随运行时间增长。
- 日志显示平均/P95 耗时；`yolo_queue` 同时包含排队与推理延迟。
- YOLO 结果携带来源帧号和提交时间，超过有效期后不会用于当前深度图。
- 看门狗先告警，持续无心跳达到故障阈值后停止流水线并向主线程抛出原因。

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
