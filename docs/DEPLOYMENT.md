# 树莓派部署清单

## 硬件准备

- Raspberry Pi 5，64 位 Raspberry Pi OS
- 两枚 IMX219 CSI 摄像头，连接顺序与 `.env` 中索引一致
- 摄像头固定牢固，测量真实光心基线
- 扬声器或耳机能够被系统音频设备识别

## 首次部署

1. 安装 `python3-picamera2`、`python3-opencv` 和 `python3-venv`。
2. 创建带 `--system-site-packages` 的虚拟环境并安装 `cloud,monitoring` 扩展。
3. 将 `.env.example` 复制为 `.env`，填写 TTS 密钥和实测基线。
4. 确认 `models/best.pt` 存在。
5. 执行 `stereo-calibrate`，生成当前设备专用标定文件。
6. 先用 `stereo-assistant --quiet` 检查左右画面和距离。
7. 用 `stereo-prebuild-tts` 生成常用播报缓存。
8. 最后执行 `stereo-assistant --headless` 验证实际使用流程。

## 验收项目

- 左右相机没有接反，校正后同一物体位于近似相同水平线。
- 0.5m、1m、2m 三个参考距离的误差处于项目允许范围。
- 行人等目标进入紧急距离后能够打断普通语音。
- 网络断开时缓存语音或本地 TTS 仍可工作。
- 连续运行一小时后内存、温度和帧率稳定。
- 性能日志中的 `capture`、`depth`、`yolo` 和 `end_to_end` P95 没有持续上升。
- 人为遮挡或断开摄像头时，看门狗能够记录故障并让进程明确退出。

## 更新部署

代码更新后执行：

```bash
.venv/bin/pip install -e ".[cloud,monitoring]"
.venv/bin/python -m compileall -q src
```

除非摄像头位置、分辨率或镜头发生变化，否则不需要重新标定。
