# 舞蹈只动一下的修复

本补丁用于已完成双眼同步更新的 X5 程序。ESP32 和 H60 无需重新烧录。补丁不包含舞蹈、跟随、眼睛配置或网球距离标定，也不包含密钥。

1. 在运行程序的 X5 终端按 Ctrl+C，等程序退出。
2. 用 MobaXterm 左侧 SFTP 将 dingdong_dance_stability_20261206.zip 上传到 /home/sunrise/。
3. 在 X5 终端执行以下命令。

```bash
python3 -m zipfile -e /home/sunrise/dingdong_dance_stability_20261206.zip /home/sunrise/dingdong_dance_20261206
cd /home/sunrise/dingdong_dance_20261206
bash start_follow.sh --tts-engine deepseek --tts-voice tide
```

如果当前使用了其他麦克风或扬声器参数，保留已经测试正常的 --mic 和 --audio-device 参数。

等待终端显示 H60 已就绪，再说一次“叮咚，跳个舞”。终端会显示开始、各段进度、结束。当前默认配置共 13 秒，顺序为 1、2、3、4、3、4。实际时长由当前 dance_config.json 决定。

舞蹈中重复口令不会重新开始。普通问题先暂存最新一条，结束后再回答。说“叮咚，停一下”可以中止动作。手柄接管和通信超时保护仍保留。

如果动作仍中断，请保留从“处理指令 dance”到“舞蹈中断”附近的终端日志。新日志会区分主程序心跳超时、H60 退出控制和串口通信异常。

可以在交互程序完全退出后单独测试动作，不能与 start_follow.sh 同时运行。

```bash
cd /home/sunrise/dingdong_dance_20261206
python3 -m dingdong.dance --run --port /dev/ttyACM0
```

自动测试 153 项通过，包括整段舞蹈模拟、重复口令、问题暂存、停止优先处理、超时取消、双眼同步和语音配置。尚未在这台实车上验证本补丁。
