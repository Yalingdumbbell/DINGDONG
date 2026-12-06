# 无电脑预览运行

当前版本默认不启用网页预览。程序会跳过网页服务、JPEG 编码、检测框、跟踪框和识图文字绘制，减少仅用于显示画面的开销。摄像头仍负责采集和识别，跟随、跳舞、DeepSeek 问答、Tide 播报和 ESP32 双眼同步继续保留。

## 更新

先按 Ctrl+C 退出旧程序。使用 MobaXterm 左侧 SFTP，将 dingdong_headless_tide_20261207.zip 上传到 /home/sunrise/。然后在 X5 执行。

```bash
python3 -m zipfile -e /home/sunrise/dingdong_headless_tide_20261207.zip /home/sunrise/dingdong_dance_20261206
cd /home/sunrise/dingdong_dance_20261206
bash start_follow.sh --tts-engine deepseek --tts-voice tide --perf-log
```

如之前有专门的 --mic、--audio-device 或 --camera 参数，继续追加已经测试正常的参数。无需重新烧录 H60 或 ESP32，无需重新填写密钥。

此包不含现场 dance_config.json、follow_config.json、ball_distance.json 或 eye_config.json，不覆盖动作参数、停车距离和眼睛地址。

## 现场测试

启动时应看到无预览模式的提示。等待 H60 已就绪后，说跟我走、停一下、跳个舞，或正常识图提问。双眼仍会随情景变化。没有网页画面是当前模式的预期行为，不需要电脑连接或 SSH 端口转发。在线问答和在线语音仍需 X5 正常联网。

--perf-log 开启后，每五秒打印一次相机循环速度、平均读取和处理耗时。它统计的是程序实际处理画面的速度，不是摄像头驱动声明的帧率，也不是网页显示速度。读取耗时包含等待摄像头帧，处理耗时包含本轮跟踪、识别及其他业务工作。跟随和识图时分别记录，便于判断下一步优化方向。没有 --perf-log 时不增加周期性能日志。

本次只移除预览开销，没有降低识别分辨率、改动距离标定或放宽控制超时。实际加速幅度尚未在 X5 上测量。如果无预览后仍慢，使用这些耗时数据进一步检查摄像头读取和识别处理。

## 临时查看画面

先退出当前程序，再运行。

```bash
bash start_follow.sh --tts-engine deepseek --tts-voice tide --preview --perf-log
```

调试预览仍使用 X5 的 127.0.0.1:8765，需要沿用已有 SSH 端口转发。原网页刷新频率保持原样，观察处理速度时以性能日志为准。关闭程序，再不带 --preview 启动，即恢复无预览模式。

166 项自动测试通过，覆盖无预览时不创建 HTTP 服务、不编码 JPEG、不绘制标注，以及跟随结果、相机心跳、识图和眼睛事件保持有效。原有舞蹈与控制保护测试仍通过。本次尚未实测 X5 帧率。
