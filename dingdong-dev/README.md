# 叮咚 X5 上位机完整代码

完整旅行演示入口已增加 `bash start_tour.sh`，包括固定问好、上海出发、识图前思考提示、谢谢后下一站、舞蹈前后台词、S6 WS2812 灯光、双眼地址与开机服务。部署见 [完整旅行版说明](docs/TOUR_FULL.md)。该入口使用独立 H60 remote 灯光固件，现场硬件仍需验证。

最新更新支持“谢谢你叮咚”等自然感谢口令结束本站问答、打断旧播报并开始下一轮识别，动物和东方明珠均两次确认，舞蹈每半秒轮换暖黄、淡绿、橙色。说明见 [灵活切站与三色灯](docs/TOUR_FLEXIBLE.md)。

遥控备选演示入口为 `bash start_remote_demo.sh`，现在默认开启预览和连续分类，无需先说识图口令。手柄移动与 X5 识图、问答同时可用，无需按 START 切换。连续确认类别后可以直接追问，说“看看这个”可识图并介绍。说“叮咚跳个舞”时才申请底盘控制，结束后自动恢复遥控。本模式禁用跟随。操作见 [连续分类与预览](docs/REMOTE_LIVE_PREVIEW.md)。尚需 X5 和 H60 实车验收。

当前开发版为 x5-headless-tide-20261207，基于同事分支 1438653 增加实车网球跟随、可调参舞蹈和 ESP32 双眼同步表情。启动交互程序后由 X5 直接申请 H60 控制，语音口令开始动作。默认语音为 Tide 男声，原手势功能的基线为 x5-20261025-final。

默认无预览运行，不启动网页服务，不做 JPEG 编码，不在画面上绘制候选框、跟踪框和识图文字。摄像头采集、识别、跟随、语音和双眼表情继续工作。使用 bash start_follow.sh --perf-log 可每五秒查看相机循环处理速度、平均读取和处理耗时。需要电脑调试画面时追加 --preview，退出后重启且不带此参数即可恢复无预览模式。实际帧率提升需要在 X5 上测量。安装步骤见 docs/HEADLESS.md。

舞蹈稳定性更新保留当前动作配置。只有收到识图口令时才做图像分类，避免无用推理拖慢主程序。舞蹈沿用 250 毫秒主程序心跳保护，跟随仍检查画面采集时间。重复跳舞口令不重新开始，舞蹈中的普通问题暂存一条，结束后回答。停止、跟随和重新识图口令仍可中断舞蹈。终端会显示舞蹈开始、各段进度、正常结束和中断原因。针对已观察到的“叮咚跳个我”识别错误，增加要求唤醒词的完整短句匹配。普通问题不会被推断为电机动作。

ESP32 表情协议 v2 使用 X5 单调时钟作为共同基准。启动时做三次往返采样，选择延迟最小的样本，每十秒重新校时并平滑修正。先准备两眼素材，再约定提前一秒的共同起点，以及每段 GIF 的共同持续时间。每帧和每次循环的截止时间从原始起点计算，不累加绘制耗时。心跳只续期，不重设动画。重连的眼睛在下一个共同循环边界加入，另一只眼睛不重启。左眼地址为 `10.47.81.173`，右眼为 `10.47.81.52`，执行 `python3 apply_eye_sync.py` 可更新现有配置并保留场景映射。详细步骤见 `docs/EYES.md`。表情通信在独立线程中执行。等待、倾听、识图、问答、跟随、找球和舞蹈继续选择六类表情，普通回答依据本地文字规则选择情绪，不增加云端请求。

## 语音开启低速跟随

### 连续追问和播报

启动后即可开放式语音聊天，每次识别到的普通话语都调用 DeepSeek Chat Completions API，由模型理解问题并生成回答。发送内容包含问题、最近四轮问答，以及已有的视觉识别类别。提问时先停车，再请求模型。舞蹈进行中会先暂存最新问题，动作结束后再回答。回答显示在页面、写入终端并由 X5 扬声器播报。播报期间暂停语音识别，完成后恢复。明确的停车、跟随、跳舞和识图口令执行相应功能。重新识图会清空对话上下文。未配置模型、认证失败或网络异常时给出提示。动态播报默认使用 DeepSeek 在线神经语音，复用问答 API Key，按语音服务文本量计费。

默认使用 `--tts-engine deepseek --tts-voice tide`，识图介绍、状态提示和大模型回答均通过 Tide 男声合成。已有 WAV 可在显式选择 espeak 本地模式时使用。`--tts-voice stella` 可切换女声。试听命令为 `python3 -m dingdong.speech --device plughw:CARD=Device,DEV=0 --engine deepseek --voice tide --text "你好呀，我是叮咚。我们一起去逛逛吧。"`。该接口返回 24 kHz 单声道 16-bit PCM，由 `aplay` 播放，网络失败时显示错误并允许下次重试。

问答默认要求模型直接返回适合播报的普通中文答案。程序同时兼容 `answer`、`final_answer`、`reply` 等常见结构字段，过滤单独的分析内容，空内容会自动重试一次。模型会结合视觉类别和最近四轮对话理解同音字、漏词、错断句和不完整代词，推断最可能的完整问题并直接回答。语气亲切轻快、通常两句话，只在无法合理推断时简短澄清。普通类别知识问题直接回答，具体个体信息只有被问及时才说明识别范围。内容准确性和语音纠错效果仍需实测。

DeepSeek 当前语音文档未列上海话支持。真正沪语可接入具备上海话音色的语音服务，例如火山引擎的沪上阿姐 BV217_streaming。沪语语音服务尚未接入当前代码，需要账号权限、API 凭证和音色实测。

当前支持按用户要求生成上海话文字表达，再由所选音色朗读。用户可以要求某次回答使用上海话常用词和句式，也可以要求改回普通话。模型会结合最近对话遵循表达风格。该功能提供方言文字风格，实际发音仍由音色决定，沪语用词和读音需要现场确认。

默认模型为 `deepseek-flash`。运行 `python3 -m dingdong.knowledge --set-key`，在隐藏输入提示中设置自己的 API Key，随后执行 `python3 -m dingdong.knowledge --check` 验证真实接口。环境变量 `DEEPSEEK_API_KEY` 优先于密钥文件。验证成功后运行 `bash start_follow.sh --mic plughw:CARD=Device,DEV=0 --audio-device plughw:CARD=Device_1,DEV=0`，按当前设备枚举配置麦克风和扬声器。先让它识别图片，等介绍结束再连续追问。

启动后终端显示“开放语音对话已开启”。普通话语直接交给大模型理解。“看看这个”等明确口令开始识图，识别结果可用于后续对话。回答结束、暂停识别变为 False 后继续说话。大模型每轮请求会显示已有的对话轮数，最多保留最近四轮。

模型接收识别类别和问题文字，回答基于其知识生成。本次实现没有开启网页搜索工具；对当前图片具体个体或需要实时资料的问题，应按模型说明补充信息或后续接入视觉与搜索能力。

### 动物图片识别诊断

语音交互的动物输入区域默认是画面短边 65% 的中央正方形，页面绿框与实际输入一致。把动物照片尽量填满该框，减少手机边框、手和环境背景。通过 `bash start_follow.sh --animal-crop 0.65 --animal-threshold 0.65` 设置区域大小和分数门槛，支持范围分别为 0.25..1 和 0.1..1。地标匹配使用整幅画面。每次提问识图时，终端输出实际模型前五类的名称、概率和接受门槛，帮助区分背景干扰、分数不足和不支持的类别。卡通、玩偶和拍摄手机屏幕的识别效果需要现场验证。

### 球像素测距

使用针孔近似 `Z = f D / p`。用同一颗球在已知距离标定后，程序使用等价公式 `Z = Z_ref * (p_ref / W_ref) / (p / W)`，其中 `p` 为球框较长边的像素长度，`W` 为画面宽度。单点标定用于估算镜头前方的距离，未做镜头畸变和相机俯仰修正。标定时保持球与镜头同高、球在画面中央并完整可见。换相机、改变镜头视角或裁剪方式后重新标定。

停止原交互程序，在代码目录执行 `bash start_follow.sh --calibrate-distance-mm 1000`。把球中心放在镜头前方实测 1000 mm 的位置。程序在该模式下只采集图像和语音，不连接 H60；采满 30 个稳定观测后保存 `ball_distance.json` 并退出。之后执行 `bash start_follow.sh --start-follow` 测试跟随。未标定时距离控制保持车轮停止。

生成的 `ball_distance.json` 包含 `reference_distance_mm`、`reference_size`、`stop_distance_mm`、`full_speed_distance_mm`、`max_distance_mm` 和 `min_diameter_px`。初始停车距离为 500 mm，从 500 到 1200 mm 逐渐加速，速度上限沿用 `follow_config.json`；超过 2000 mm 或目标直径不足 8 像素时停车。修改此文件后重新启动程序。此估计主要是镜头前方光轴方向距离，实际地面距离还受安装角度和网球高度影响。

首次锁定要求球在画面中央区域，之后按位置与大小连续性排除明显跳变的候选。几何面积门槛为 30 像素，支持较小的远处目标。多个合理候选仍停车，球离开视野时不发送前进指令。颜色和形状识别仍可能把外观相近的圆形物体当作球，测距公式本身不能确认目标类别。现场先手持单个球完成标定和跟随验证。

诊断跟随时，可运行 `bash start_follow.sh --start-follow`。此选项在启动后直接进入找球与实车跟随，测试前留出空间，Ctrl+C 停止。普通启动继续由语音口令开始动作。终端会输出录音设备、每五秒一次的音频电平、识别到的文字、匹配的指令，以及跟球时每秒一次的状态和网球坐标。没有语音文字时，先用 `arecord -l` 确认录音设备。

网球检测使用黄绿颜色与形状筛选。当前 HSV 范围为 `[18, 40, 50]` 至 `[55, 255, 255]`，最小面积 80 像素，最小圆度 0.50。预览的橙色框表示形状筛选候选，绿色框表示追踪轨迹；页面同时显示候选数、轨迹数和四帧锁定进度。只有当前帧的唯一候选匹配唯一轨迹时才更新跟随目标。检测通过后的几何分数在传给 ByteTrack 时设置最低门槛 0.65，避免形状得分被当成分类概率而无法建轨。原始几何分数仍显示在橙色框上。现场仍需测试反光和遮挡情况。

舞蹈开发版为 `x5-dance-no-start-20261206`，启动后等待终端显示 H60 已就绪，即可说“叮咚跳个舞”，用“停一下”“停止跳舞”取消。跳舞、跟随和识图共用一个 H60 控制线程。可以拔掉手柄使用；连接手柄时操作它会取消动作。舞蹈结束后停车回中，等待新的口令。摄像头停止更新时取消舞蹈。

舞蹈调参文件为 `dance_config.json`，每次收到跳舞口令时重新读取。四个 `stages` 依次对应小幅顺逆转身、左右前进、原地顺时针转身、前后往返。`sequence` 控制整套顺序，当前为 `[1, 2, 3, 4, 3, 4]`。每个段落的参数如下。

| 字段 | 含义 |
|---|---|
| `repeat` | 该段动作序列的重复次数 |
| `moves[].left_mm_s` / `right_mm_s` | 左右轮速度，正数前进，负数后退，上限正负 120 mm/s |
| `moves[].seconds` | 该次走动持续时间，包括起停过渡 |
| `pause_seconds` | 每次走动之后的停车间隔，头部可继续摆动 |
| `ramp_seconds` | 每次走动起步和收尾的速度过渡时间，越短动作越急促 |
| `yaw_degrees` | 左右转头幅度，正负该角度，允许 0..60 度 |
| `head_period_seconds` | 转头完成一个往返的时间，越短转头越快，最低 0.3 秒 |
| `pitch_degrees` | 头部上下固定角度，允许正负 20 度，舞蹈初值为中位 0 |

示例：增加第一段的 `repeat` 可以多做几次顺逆转身，同时增加该段时长。第四段的 `head_period_seconds` 从 0.5 改为 1.0，转头往返时间就会加倍。修改后保存，下一次说跳舞时生效。参数格式和范围错误时停车并在终端报告原因。

单段调试时先关闭占用串口的跟随/手势程序，在代码目录执行 `python3 -m dingdong.dance --stage 1`，查看时长和配置。加 `--run --port /dev/ttyACM0` 后连接 H60 并立即执行该段一次。去掉 `--stage 1` 则按顺序执行四段。调试入口的 Ctrl+C 和手柄均可取消动作，画面不参与该独立入口，调度循环中断会触发停车。

第一段正负 20 度摆头，共 3 秒。第二段左前、右前各一次，共 4 秒。第三段左右轮反向、原地顺时针转动并摆头，共 1.5 秒。第四段前后往返两次，共 1.5 秒。整套按第一、二、三、四、三、四段顺序执行，总时长 13 秒，已包含停车间隔和起停过渡。第三段实际转过的角度取决于轮距、地面和滑动，需要实测。第二段为向左、向右前进的弧线。全部完成后停车，等待新的口令。

在 X5 上解压代码后运行 `bash start_follow.sh`。脚本沿用 `/home/sunrise/animal-guide` 中的模型、音频、知识资料、Vosk 和 `.dialogue-deps`，以及 `tennis-guide` 中的 `.deps` 和 `rdk_model_zoo`。先停止占用摄像头或 H60 串口的原程序。默认使用 `/dev/video0`、`/dev/ttyACM0` 和原程序的 USB 音频设备。

启动后等待 H60 已就绪，再说“叮咚跟我走”。稳定检测到单个网球四帧后，先在原地轻点头，再跟随。球偏左向左转，偏右向右转，居中时前进。球足够近、检测丢失或画面超过 0.25 秒未更新时，轮速清零。点头过程中丢球也停车并恢复俯仰中位。手柄接管或通信故障后需要重新启动程序。说“停一下”停止跟随，说“看看这个”或“我们到了”先停车再识图。串口占用时立即报告错误退出，停止其他占用者后重试。

`follow_config.json` 中前进上限为 60 mm/s，原地转向每轮上限为 35 mm/s，起步加速度为 80 mm/s²，点头为正负 4 度、2 秒一次。跟随时保持头部俯仰中位。`nod_degrees` 设为 0 可关闭点头。原手势入口的动作参数单独由 `config.json` 管理。

`stop_size` 为球框平均边长与画面宽度之比，初值为 0.12。该值需要用实际网球、镜头和跟随距离在现场标定。首次架空车轮检查方向，然后在空地低速测试。已有轮子低速起不来的历史情况，需要现场确认左右轮最低可用速度。此版本尚未完成实车验收，也没有障碍物检测。

显式启用 --preview 后，预览绑定 X5 本地端口 8765。在 Windows PowerShell 使用 `ssh -t -L 8765:127.0.0.1:8765 sunrise@X5_IP 'bash /home/sunrise/dingdong_dance_20261206/start_follow.sh --preview'`，电脑浏览器打开 `http://127.0.0.1:8765`。默认无预览模式不会监听该端口。控制程序在独立线程中发送指令，串口断开或应答异常时取消跟随，恢复通信后需要新的授权。

适用环境为 RDK X5、官方 Ubuntu 22.04、TROS Humble、USB 摄像头，以及通过 USB 通信口连接的 H60 控制板。默认串口 /dev/ttyACM0，115200 波特率。板子已有 pyserial 时不必重新安装。

## 已整合功能

- 接收官方 hand_gesture_detection 的识别结果，默认话题 /hobot_hand_gesture_detection。
- 比耶时转圈再点头，张开手掌时摇头再后退。
- 拇指向左或向右时，先转向、短暂停顿，再向前走一小段。转向按时间控制，需要按实车调整，不保证固定角度。
- 上电遥控。识别程序启动后单按 START 申请，确认后进入手势模式。再次按 START 退出。其他手柄操作仍可接管。
- 输出 H60 保存的退出原因和手柄数据，便于排查无人操作时退出的问题。
- 摄像头启动前等待系统时间有效并稳定五秒。等待不会在三分钟后退出，时间满足条件后自动继续。此脚本只检查时间，不负责校时。
- 保留过期视觉消息过滤、手势稳定确认、重复触发限制和视觉中断停车。

蜂鸣器和 START 事件由 H60 固件实现。本包与当前使用的 dingdong_exit_diagnostics.hex 配套。开机短音只表示 H60 已启动，不能表示 X5 已就绪。进入手势模式两声短音，退出一声长音，申请过期或控制通信超时三声短音。刚开机应等 X5 摄像头和识别启动后再按 START。

## 更新现有 X5

完整包内不包含 config.json，只提供 config.example.json，避免解压时覆盖板子上已经调好的参数。prepare_config.py 会备份原配置，补齐缺少的字段，保留串口和动作参数，并设置上电遥控及启用 START 申请。

将 dingdong_x5_latest_20261025.zip 上传到 /home/sunrise。先架空轮子，再执行。

```bash
sudo systemctl stop dingdong
python3 -m zipfile -e /home/sunrise/dingdong_x5_latest_20261025.zip /home/sunrise/dingdong_x5
cd /home/sunrise/dingdong_x5
python3 prepare_config.py
sudo bash install_service.sh
sudo systemctl start dingdong
sudo journalctl -b -u dingdong -n 30 -f -o cat
```

prepare_config.py 如果提示配置校验失败，先修正所报告的参数，不要继续启动运动。

新板首次安装也可以使用上述步骤。原配置不存在时，prepare_config.py 使用代码内默认值创建 config.json。示例配置供查看，不必手动复制。

看到 Fresh gesture messages received 表示上位机收到了有效视觉消息。此时单按 START，两声短音后可以测试手势。MCU granted host control 表示 H60 已确认控制权。Victory: turn then nod 表示动作已触发；末尾附带 recognition only, no motion 时表示只识别、不执行动作。

日志窗口按 Ctrl+C 只退出日志查看。若误按 Ctrl+S 导致终端暂停，可以用 Ctrl+Q 恢复显示。

## 动物图片科普

将单张动物照片对准摄像头预览中的方框。连续四次识别到同一种动物后，USB 扬声器会播放中文科普。同一张图持续出现在画面里时只播一次。支持狗、猫、狮子、老虎、大象、大熊猫、小熊猫、斑马、王企鹅和棉尾兔图片。程序通过 OpenCV 在 CPU 上运行，模型准备好后可以离线使用。

在 Linux 安装 OpenCV 和音频依赖，并准备 ONNX Model Zoo 的 SqueezeNet 1.1 模型：

```bash
sudo apt install python3-opencv espeak-ng alsa-utils
mkdir -p ~/animal-model
curl -fL https://media.githubusercontent.com/media/onnx/models/main/validated/vision/classification/squeezenet/model/squeezenet1.1-7.onnx -o ~/animal-model/squeezenet1.1-7.onnx
curl -fL https://cdn.jsdelivr.net/gh/onnx/models@main/validated/vision/classification/synset.txt -o ~/animal-model/synset.txt
```

离线 X5 可以从电脑拷贝这两个文件到 `~/animal-model`，并用同架构的 Ubuntu 22.04 安装包准备依赖。进入项目目录后可单独测试扬声器、用已保存的照片试播，或在图形会话里打开摄像头：

```bash
python3 -m dingdong.speech
python3 -m dingdong.animal_guide --image /path/to/animal.jpg
python3 -m dingdong.animal_guide --camera /dev/video0
```

如果摄像头被手势服务或其他预览程序占用，先结束占用摄像头的程序。按 Q 或 Esc 退出预览。没有显示器时，在摄像头命令后加 `--no-preview`，按 Ctrl+C 退出。若默认扬声器没有声音，用 `aplay -l` 查看声卡号及设备号，再添加例如 `--audio-device plughw:1,0`。测试画面时可以加 `--mute`。该程序独立运行，不连接 H60。

### 上海东方明珠

在模型目录下放置 `landmarks/oriental-pearl/*.jpg` 参考照片后，程序会离线比对图片特征，匹配时播报东方明珠的中文讲解。放到镜头前的实际卡片图片也可以作为参考图加入目录，重启程序后生效。识别范围取决于参考照片，新角度、插画或大幅裁剪的图片可能需要添加对应参考图。离线播报文件放在模型目录的 `audio/oriental-pearl-tower.wav`。

可问“这是什么建筑呀”“这是什么塔”或“介绍一下”。讲解中的位置及高度来自[上海市政府介绍](https://english.shanghai.gov.cn/en-ScenicSpots/20231205/19a5f5184eca45728fd57a4d4c8efc61.html)。

### 语音提问与浏览器预览

已部署的 X5 可通过 `~/animal-guide/run-dialogue.sh` 启动。它用离线 Vosk 普通话模型监听“这是什么动物呀”“它叫什么”等问题，用提问后的连续画面确认动物，再播放对应的 WAV。播报时暂停识别语音。设备可以用 `--mic`、`--audio-device` 和 `--camera` 指定。

从 Windows 的项目目录启动并转发预览端口：

```powershell
ssh -t -o ExitOnForwardFailure=yes -L 8765:127.0.0.1:8765 -i .codex-vm/id_vm_admin sunrise@192.168.127.10 ~/animal-guide/run-dialogue.sh
```

保持 SSH 窗口打开，在 Windows 浏览器访问 `http://127.0.0.1:8765`。按 Ctrl+C 停止。画面中的方框是分类区域，标签显示动物类别和模型分数。

如果 X5 已同时部署网球追踪，可将 SSH 命令末尾改为 `~/animal-guide/run-interactive.sh`。说“叮咚跟着我”切到网球追踪，说“这是什么动物呀”清零模拟轮速并切到动物识别。回答后等待下一条口令，也可以说“停下来”退出跟球状态。此入口在浏览器显示模拟轮速，不向 H60 发送指令。

### DeepSeek 在线科普问答

识别到动物或东方明珠后，可以问“它有多高”“它吃什么”等后续问题。程序从 X5 的 `~/animal-guide/knowledge/<主题>/` 读取资料，向 DeepSeek 发送识别主题、提问文字及少量候选资料。模型只选择资料编号，页面回显对应的原文和文件名。摄像头画面和麦克风录音在 X5 本地处理。原有识图和预录讲解可离线使用，联网补充回答显示在页面，也可以用浏览器的“朗读资料回答”按钮播放。

在 X5 上配置 API 密钥，输入时终端不会显示。也可用环境变量 `DEEPSEEK_API_KEY`。默认使用 `deepseek-flash`，可通过 `--deepseek-model` 指定模型。

```bash
umask 077
mkdir -p ~/.config/dingdong
read -rs -p 'DeepSeek API key: ' key
printf '%s\n' "$key" > ~/.config/dingdong/deepseek.key
unset key
chmod 600 ~/.config/dingdong/deepseek.key
```

重启交互程序。资料目录结构示例为 `knowledge/oriental-pearl-tower/01-shanghai.md`、`knowledge/dog/feeding.txt`。资料使用 UTF-8 的 `.md` 或 `.txt`，每行写一条审核过、适合直接展示给儿童的完整答案，建议不超过 220 字。可从 Windows 项目目录把本地 `knowledge` 目录上传到 X5，`X5_IP` 换成有线或热点地址：

```powershell
scp -r -i .codex-vm/id_vm_admin .\knowledge sunrise@X5_IP:animal-guide/
```

上传后下一次提问会读取新资料，无需重启。PDF、Word 文件先整理为上述文本格式。资料用于检索问答，上传不会重新训练模型。请放入允许发送给 DeepSeek 的科普资料。

## H60 S6 全灯状态

灯光默认暖黄 `(255,192,80)`。成功识图或找到知识资料后显示淡绿 `(155,255,170)` 2.5 秒，网球追踪模式显示橙色 `(255,105,20)`。停止跟球、无法确认答案或状态失效后回到暖黄。

X5 交互程序与持有串口的 `dingdong` 服务使用同一个 `DINGDONG_RGB_STATE` 绝对路径，例如 `/home/sunrise/animal-guide/runtime/rgb-state`。通过服务环境变量为桥接程序配置该路径，启动交互程序时使用同一环境变量或 `--rgb-state`。两者必须能以服务用户读写该路径。启用前先完成 H60 固件集成。

将 `firmware/h60_rgb.c` 和 `firmware/h60_rgb.h` 加入 H60 固件工程。用板上 S6 的实际驱动实现 `H60RgbFill`，将 RGB 颜色写给所有灯珠，并按灯带规格设置灯珠数量及颜色顺序。初始化驱动后调用 `h60_rgb_init`，周期调用 `h60_rgb_tick`。在 CRC 校验成功后的串口分发里，把 `0x18` 的三字节 RGB 载荷交给 `h60_rgb_set`，用原协议格式返回 `0x98` ACK，状态字节使用函数返回值，模式使用当前模式，剩余载荷填零。灯光命令不参与运动授权或运动看门狗。约两秒未收到灯光命令时固件回到暖黄。

## 动作参数

默认轮速为 120 mm/s。比耶转圈三秒，再点头。张开手掌先摇头，再后退 0.6 秒。左右指默认转向 0.6 秒，停顿 0.2 秒，再以 120 mm/s 前进 0.8 秒。旧配置中的已有校准值会保留，实际数值以板子的 config.json 为准。

手势需稳定保持，建议保持一秒。相同手势持续不放只触发一次，收回手约一秒后再做。完整手部要出现在摄像头画面内。

## 文件说明

| 文件 | 用途 |
|---|---|
| run.sh | 启动时间检查、官方识别程序和上位机 |
| wait_clock.py | 等待有效且稳定的系统时间 |
| install_service.sh | 安装和启用开机服务 |
| prepare_config.py | 初始化或合并当前配置 |
| config.example.json | 默认配置示例 |
| dingdong/bridge.py | 识别订阅、动作调度、控制申请和诊断日志 |
| dingdong/core.py | 通信帧、手势确认和动作阶段 |
| dingdong/transport.py | 串口请求、回复和退出原因查询 |
| dingdong/cli.py | 单独调试串口和动作 |
| apply_*_update.py | 旧版配置迁移工具，新整合包使用 prepare_config.py 即可 |
| tests/ | 无需 ROS 和实机的自动测试 |
| RELEASE.json | 版本、兼容固件和验证信息 |

## 测试与已知情况

在项目目录运行 python3 -m unittest discover -s tests。测试不需要连接机器人，也不替代实机测试。

实机已观察到成功申请控制、有效视觉消息和比耶动作触发。此前摄像头曾出现 Invalid v4l2 format 并退出，后续独立摄像头测试及整套程序测试没有复现。该间歇性问题尚未确认根治，本包未修改官方摄像头驱动。日志中的退出原因应结合当时的实际操作判断。

若摄像头停止供图，上位机会取消动作并发送零速。识别进程存在但摄像头子进程退出时，服务可能仍显示运行，须结合 No fresh vision 和相机错误判断。服务不会自动重启整个识别程序，避免意外重新申请控制。无网络且系统时间始终不正确时，会持续等待，需要先解决系统时间。

本包仅包含 X5 上位机代码、配置示例、说明和测试，不包含 STM32 源码、烧录固件或 /opt/tros 中的模型和算法安装包。当前配套 H60 固件已烧录时无需再次烧录。

## 绿色网球追踪测试

已部署的 X5 可以通过 SSH 转发在 Windows 浏览器查看实时追踪。先退出占用摄像头的动物问答，然后在 Windows 项目目录运行：

```powershell
ssh -t -o ExitOnForwardFailure=yes -L 8765:127.0.0.1:8765 -i .codex-vm/id_vm_admin sunrise@192.168.127.10 ~/tennis-guide/run-tennis.sh --camera /dev/video0 --web-port 8765 --records live-tracks.jsonl
```

浏览器打开 `http://127.0.0.1:8765`。橙框是 HSV 检出的候选球，绿框和编号是 ByteTrack 确认的轨迹。按 Ctrl+C 结束，逐帧记录保存在 X5 的 `~/tennis-guide/live-tracks.jsonl`。

测试入口用 OpenCV 对相机或视频画面做 HSV 分割，按面积、圆度和长宽比筛出黄绿色球框。轮廓圆度与长宽比的乘积作为候选分数，交给 [RDK Model Zoo 的官方 ByteTrack](https://github.com/D-Robotics/rdk_model_zoo/blob/main/samples/vision/bytetrack/runtime/python/README.md) 关联相邻帧。每帧都推进跟踪器，暂时丢球时可以保留待恢复的轨迹。整个测试在 CPU 上运行，无需下载 BPU 模型。入口只处理视频、预览和记录。

在 RDK X5 的 Ubuntu 22.04 上，从项目根目录准备依赖和官方源码：

```bash
sudo apt install git build-essential python3-dev python3-venv python3-opencv python3-scipy
python3 -m venv --system-site-packages ~/venvs/dingdong-tennis
source ~/venvs/dingdong-tennis/bin/activate
python -m pip install 'numpy>=1.22,<1.24' wheel Cython 'lap==0.5.12'
python -m pip install --no-build-isolation 'cython-bbox==0.1.5'
git clone --depth 1 --filter=blob:none --sparse https://github.com/D-Robotics/rdk_model_zoo.git "$HOME/rdk_model_zoo"
git -C "$HOME/rdk_model_zoo" sparse-checkout set samples/vision/bytetrack/runtime/python
```

先用包含滚动网球的视频回放。SSH 下可直接生成带框的 MP4 和逐帧 JSONL：

```bash
python -m dingdong.tennis_tracking --model-zoo "$HOME/rdk_model_zoo" \
  --input tennis.mp4 --output tracked.mp4 --records tracks.jsonl
```

实机测试时，把摄像头路径换成你的 USB 摄像头。如果叮咚服务正在使用同一个设备，先停掉服务以释放摄像头，测试结束后再启动原服务。有桌面环境时可以加 `--preview`，按 Q 或 Esc 退出。

```bash
python -m dingdong.tennis_tracking --model-zoo "$HOME/rdk_model_zoo" \
  --camera /dev/video0 --max-frames 300 --output live.mp4 --records live.jsonl
```

JSONL 保留 `frame`、`candidates` 和 `tracks`。每条轨迹包含 `track_id`、原图像素框 `bbox_xyxy`、球心 `center_xy` 和形状分数。新增的 `frame_size_px` 按宽、高存储，`candidate_boxes` 按 `[x1, y1, x2, y2, score]` 记录送入 ByteTrack 前的候选。候选为零时可检查 HSV 阈值和最小面积。有候选但没有轨迹时，可结合前后帧检查轨迹确认和关联。球过远、运动模糊、相邻帧球框重叠太低或场景里有同色圆物时，可能丢轨、换 ID 或误检。

`timing_ms` 分别记录读取画面、检测和跟踪更新的本机耗时，可用同一段录像比较优化前后的各阶段。`read` 包含等待摄像头或解码视频的时间。检测复用该视频流的 HSV 和掩膜缓冲区。同一条流使用固定分辨率，分辨率在中途变化时，程序报告出错帧并结束本次处理。
