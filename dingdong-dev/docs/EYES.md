# 双眼同步部署

本版在现有语音、网球跟随、舞蹈和表情程序上更新。默认语音为 Tide 男声。已有动作参数、网球距离标定、Wi-Fi 密码和 API Key 不会被更新包覆盖。

| 眼睛 | 地址 |
| --- | --- |
| 左眼 | http://10.47.81.173 |
| 右眼 | http://10.47.81.52 |

## 同步方式

X5 的单调运行时间是共同基准。两块 ESP32 使用 `esp_timer_get_time()`，以 64 位毫秒保存本地时间。开始时进行三次 HTTP 往返校时，选延迟最小的样本，每十秒重新校时。普通系统日期和网络校时造成的日期跳变不影响播放。

两眼先返回当前表情的 GIF 片段数量、帧数和原始总时长。X5 为每个对应片段取两眼中较长的时长，累加成共同周期。两眼确认准备后，收到相同的动画 ID、共同起点、片段时长和循环周期，约提前一秒预约开始。第一份 GIF 在预约时提前打开，屏幕等到约定时间才开始绘制。

每一帧的截止时间按下面的关系计算。

```text
帧截止时间 = 共同循环起点 + 片段起点 + 原始累计帧时长 × 共同片段时长 / 原始片段总时长
```

绘制、解码和 HTTP 耗时不加入下一帧或下一次循环的起点。短暂延迟后会追赶当前时间。GIF 的透明和增量帧仍按顺序解码，每次主循环最多处理三帧，较长阻塞后直接按当前共同周期恢复，避免积累播放时间偏差。循环之间没有额外的 250 毫秒间隔。

普通心跳使用独立接口，只延长六秒的连接保持时间。相同 ID 的重复提交不会重设共同起点。某只眼睛重启、掉线或连接保持时间过期后，它会保留原来的共同起点，在下一个共同周期边界加入，已经正常播放的另一只眼睛继续运行。

这是一套基于 Wi-Fi 的软件同步方案。网络延迟不对称、SD 卡和实际屏幕绘制仍可能产生短暂误差。状态会显示校时误差估计和渲染迟到时间。代码及模拟通过不等于已经测得两块实物屏幕的误差。当前开发环境未连接上这两个 IP，尚未进行实机同步精度验证。

## 先升级两块 ESP32

两块都需要新固件。只升级 X5，旧固件无法使用同步协议 v2。

本机工程已更新在 `D:\code\DINGDONG\esp32s3-gif-player`。原来的 `include/wifi_local.h` 保留，确认它仍填写与 X5 相同的 Wi-Fi。新下载的代码包不带密码，请复制 `include/wifi_local.example.h` 为 `include/wifi_local.h` 再填写。

电脑 PowerShell 中，先只插左眼板，查询串口。

```powershell
cd D:\code\DINGDONG
.\output\eyes.cmd ports
```

将下面的 COM6 替换为实际编号。

```powershell
.\output\eyes.cmd upload-left COM6
```

等待 SUCCESS，再换右眼板，查询实际串口并烧录。

```powershell
.\output\eyes.cmd ports
.\output\eyes.cmd upload-right COM7
```

左右角色由这两个命令直接选择，无需反复修改 Wi-Fi 文件中的左右眼宏。也可在安装 PlatformIO 的电脑执行 `pio run -e eye-left -t upload --upload-port COM6` 和对应的 `eye-right` 命令。

查看串口日志使用 `eyes.cmd monitor COM实际编号`，115200 波特率。新固件会输出 `Sync protocol v2 ready`。两眼仍使用原来的供电和显示接线。

烧录后从串口确认 Wi-Fi 地址。若热点重新分配了 IP，按实际地址修改 X5 的 `eye_config.json`。本次配置脚本每次运行都会写回上表指定的两个地址。

Arduino IDE 用户可沿用工程，使用 Arduino-ESP32 2.0.17、AnimatedGIF 2.2.2、Arduino_GFX 1.4.9。选择原生硬件 USB Serial/JTAG 模式并开启 USB CDC On Boot，左右角色仍可在 `wifi_local.h` 中设置。PlatformIO 已固定这些依赖并开启原生 USB 日志。

## 素材要求

对应表情文件夹内，左右 GIF 的数量和排序需要对应。允许帧数、帧时长不同，会按各自的原始时间轴拉伸到共同片段时长。两个毫不对应的动作 GIF 即使时间一致，也不会自动变成相同的眨眼动作。需要准确对应的动作时，应使用配对素材。

每个文件夹最多 16 份 GIF，单份最多 2048 帧或 60 秒，当前画布支持 240×240。整个共同周期最多两分钟。calm 保留每份 GIF 连播两遍的原设置，其他表情每份一次。

ZIP 附有 `sd_left/emotions` 和 `sd_right/emotions` 示例。原素材能够对应时继续使用。需要换示例时，先备份 SD 卡原来的 `emotions` 文件夹，再以整套对应目录替换，避免混入旧文件后数量不一致。上传 GIF 后，重新启动 X5 程序重新准备同步计划。

## 更新 X5

在原来运行对话程序的窗口按 Ctrl+C 停止。用 MobaXterm 将 `dingdong_eye_sync_x5_20261206.zip` 上传到 `/home/sunrise/`。

```bash
cd /home/sunrise
tar -czf "dingdong_before_sync_$(date +%Y%m%d_%H%M%S).tar.gz" dingdong_dance_20261206
python3 -m zipfile -e dingdong_eye_sync_x5_20261206.zip dingdong_dance_20261206
cd /home/sunrise/dingdong_dance_20261206
python3 apply_eye_sync.py
```

配置脚本只更新眼睛地址，保留现有 `events` 场景映射。更新包不覆盖 `dance_config.json`、`follow_config.json`、`ball_distance.json` 或已有 `eye_config.json`。

先进行独立双眼测试。此命令只控制眼睛，不打开 H60、摄像头或扬声器。

```bash
python3 -m dingdong.eye_sync --config eye_config.json --emotion calm --seconds 20
```

观察两眼眨眼是否同步。返回状态应满足两眼 `synchronized` 都为 true，`start_at_ms` 和 `period_ms` 相同。开始前 `scheduled` 为 true，到预约时间后 `playing` 为 true。

普通心跳应只出现 `/api/heartbeat`，不会每秒打印新的定时启动信息。可以再测 joy。若提示素材数量不同，先核对两个表情目录的 GIF 数量和排序。

等待独立测试结束，或按 Ctrl+C 退出后，再启动完整程序。

```bash
bash start_follow.sh --tts-engine deepseek --tts-voice tide
```

原来测通的 `--mic`、`--audio-device` 参数继续使用。语音识图、连续追问、跟随和跳舞功能保留。预览网页新增共同周期和校时误差估计。Tide 仍使用现有 DeepSeek Key，无需更换问答服务。

## 同步接口和诊断

| 接口 | 用途 |
| --- | --- |
| GET /api/clock | 返回本地接收、发送时间和重启标识 |
| POST /api/clock | 设置 X5 时间偏移和校时误差估计，持续校时采用平滑修正 |
| POST /api/prepare | 准备当前表情，返回 GIF 片段时长和帧数 |
| POST /api/commit | 提交共同起点、加入时刻及片段时长 |
| POST /api/heartbeat | 只续期，不含重新播放指令 |
| GET /api/status | 查询角色、动画 ID、起点、周期、相位、帧号和迟到时间 |
| POST /api/expression | 保留原单眼网页和 CLI 的即时表情测试 |

新 X5 进程有新的时间域标识。ESP32 重启标识变更时需要重新校时。旧的表情请求序号会被拒绝，防止过时的准备消息覆盖新计划。心跳和时间同步都在眼睛工作线程中执行，不等待它们的电机和摄像头线程继续运行。

`clock_error_ms` 是基于往返时间和平滑修正量的估计，`frame_late_ms` 是帧绘制完成相对计划时间的迟到量。两次 HTTP 返回是在不同时刻取样，不能直接把两个返回的 `phase_ms` 相减当作实物屏幕的同步误差。

本机 142 项 Python 测试通过，包含重复心跳、准备失败、丢失提交或确认、重启后按共同边界加入、Tide 默认音色及原有语音和动作。C++ 测试验证时钟换算、30 分钟的模拟时钟漂移、绝对帧时间和实际 GIF 元数据。模拟的正负时钟漂移在持续校时下保持有限偏差，该结果不代表实物精度。左右角色的完整 ESP32 固件均编译通过，协议参数测试也通过。

ESP32 计时采用 Espressif 官方 ESP Timer API，文档为 https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/system/esp_timer.html 。
