# 叮咚 BPU 人体检测与跟踪测试

## 时间戳偏差修复

当前已确认检测约 30 帧/秒，但跟随提示停车。进一步检查发现地瓜官方 USB 摄像头源码 include/hobot_usb_cam/utils.hpp 的 get_epoch_time_shift_us 中，将 timeval 中已经为微秒的 tv_usec 又除以了 1000。这会使计算出的相机时间戳平白落后，偏差随启动时刻的微秒部分变化。用户两次启动分别约 220 和 630 毫秒，符合这种现象。尚未检查 X5 现有二进制的具体编译版本，需用独立修复版运行验证。

此次修复在相机驱动生成采集时间戳的位置纠正单位，没有把收到旧画面的时间当作新的采集时间，也没有扩大跟随有效期。状态提示同时修正，持续收到旧时间戳画面时会明确显示时间戳年龄，不再被覆盖成消息超时。监视器也会分别显示相机和检测结果的时间戳年龄，便于排查真实传输延迟。

先退出所有测试程序，将 dingdong_bpu_timestamp_fix_20261207.zip 上传到 /home/sunrise/，然后执行。

```bash
python3 -m zipfile -e /home/sunrise/dingdong_bpu_timestamp_fix_20261207.zip /home/sunrise/dingdong_bpu_person
cd /home/sunrise/dingdong_bpu_person
bash build_camera_fix.sh
```

使用现有 CMake 和 C++ 编译器直接编译，不需要 colcon，也不重新下载算法模型。修复版安装在当前目录的 camera_install，系统 /opt/tros 文件保持原样。源码已随压缩包提供，不需要 X5 连接 GitHub。首次编译需要等待，若 CMake 提示缺少某个开发库，请保留完整报错，不必重新刷机。

看到相机时间戳修复已编译后，再运行模拟跟随。

```bash
bash start_follow.sh --dry-run
```

启动检查应显示相机时间戳修复版本已加载，路径位于 /home/sunrise/dingdong_bpu_person/camera_install。关注相机时间戳年龄和检测画面时间戳年龄。若实际画面仍旧，会继续停车，不会自动放宽有效期。请先发回新日志确认，再进行实车测试。

临时使用系统原驱动做纯检测对照，可执行 DINGDONG_SKIP_CAMERA_OVERLAY=1 bash start_all.sh。原语音程序的启动方式不受本目录修复版本影响。

源码来源和校验信息见 CAMERA_FIX_SOURCE.json，完整开源许可证保留在 camera_src/hobot_usb_cam/LICENSE 和各源码文件头。生产构建仅额外关闭测试用 lint 依赖，并安装从本机 SDK 复制的摄像头标定配置。43 项本地辅助测试及 Python 编译检查通过；Linux C++ 构建与修复效果仍需在 X5 验证。

官方错误所在源码 https://github.com/D-Robotics/hobot_usb_cam/blob/develop/include/hobot_usb_cam/utils.hpp

本测试使用 X5 已安装的地瓜官方 mono2d_body_detection、hobot_usb_cam 和 hobot_codec。原叮咚程序、DeepSeek/Tide、双眼、H60 固件和现场参数均保留。测试目录独立。默认 start_all.sh 只做检测；start_follow.sh 明确启用 H60 实车跟随；--dry-run 只模拟轮速。

## 新增人体跟随

将 dingdong_bpu_person_follow_20261207.zip 上传到 /home/sunrise/。先退出旧的 BPU 测试、原交互程序和其他占用 H60 的程序，然后执行。

```bash
python3 -m zipfile -e /home/sunrise/dingdong_bpu_person_follow_20261207.zip /home/sunrise/dingdong_bpu_person
cd /home/sunrise/dingdong_bpu_person
bash start_follow.sh --dry-run
```

模拟模式同时启动检测、监视和轮速计算，不连接 H60。站在画面中央，先让画面只有一个人。连续确认 10 个不同的新帧后锁定 ID。稍微退远，让人体框变窄，再左右移动，检查计划轮速与目标编号。

退出模拟模式后，实车测试使用下面命令。默认串口为 /dev/ttyACM0，也可追加 --port 指定。

```bash
bash start_follow.sh
```

此命令申请 H60 控制，不需要按手柄 START。唯一目标确认后自动开始低速跟随。默认前进上限 40 mm/s、最低目标前进速度 30 mm/s、原地转向上限 30 mm/s，并限制加速度。方向偏离时先原地转向，居中后直走。没有后退或点头动作。

按一次 Ctrl+C，会向 H60 发送零轮速并停止整组程序。手柄接管、H60 拒绝控制或串口异常会退出跟随，不自动重新申请。H60 原有 500 毫秒通信超时停车仍保留。不能与原语音程序同时运行，两者都会占用相机和串口。当前是独立人体跟随试验，语音、舞蹈和双眼程序仍保留在原目录，尚未合并成同一个交互入口。

目标锁定后不自动切换到其他 ID。目标丢失、消息超过 250 毫秒未更新、采集画面超过 350 毫秒或时间戳异常时停车。同一个 ID 返回后需重新连续确认。跟踪 ID 变化时，需要退出后重新选择。可追加 --target-id 3 指定当前监视器中的 ID；重新启动检测后 ID 可能变化。

350 毫秒是采集画面的年龄上限，250 毫秒是新检测结果的到达间隔上限。当前 BPU 日志已显示约 220 毫秒的上游图像延迟，因此两者分开检查，不用收到消息的时间冒充相机采集时间。ROS 回调使用最新一条消息，重复帧不能刷新目标有效期。

### 停车与调参

首次启动会从 person_follow_config.example.json 创建 person_follow_config.json，以后更新包不会覆盖这个现场配置。修改后重启跟随生效。

```bash
nano person_follow_config.json
```

| 参数 | 默认值 | 用途 |
| --- | --- | --- |
| forward_speed_mm_s | 40 | 前进上限，允许范围至 60 |
| minimum_forward_mm_s | 30 | 开始前进后的最低目标速度，仍会缓慢加速 |
| turn_speed_mm_s | 30 | 原地转向轮速，允许范围至 60 |
| stop_width_ratio | 0.34 | 人体框宽度占画面宽度达到此值时停车 |
| resume_width_ratio | 0.30 | 停车后，人体框缩小到此值才恢复前进 |
| steering_sign | 1 | 左右转向与目标相反时，退出后改为 -1 |

停车先按人体框宽度判断，不是精确距离。原网球 0.5 米标定不能用于人体。截图中人体几乎占满高度，因此这次使用宽度粗估远近。姿势、衣服和身体方向仍会影响估计，当前不具备避障功能。

状态显示已靠近而车不走时，先站远一点，让人体框变窄。需要调整停车位置时，先观察模拟模式的宽度占比，再调整 stop_width_ratio 和 resume_width_ratio，后者应小于前者。

本次已经由用户确认三个包的安装前缀均为 /opt/tros/humble。自动 SSH 登录尚未成功，因此以下启动与实机验证需在已经登录 X5 的 MobaXterm 终端执行。

## 上传与检查

将 dingdong_bpu_person_follow_20261207.zip 上传到 X5 的 /home/sunrise/。先退出旧的检测、跟随和监视程序，在终端执行。

```bash
python3 -m zipfile -e /home/sunrise/dingdong_bpu_person_follow_20261207.zip /home/sunrise/dingdong_bpu_person
cd /home/sunrise/dingdong_bpu_person
bash check.sh
```

检查通过会显示已安装的模型路径。程序优先读取本机官方 launch 中的模型默认值，兼容旧版 .bin 和新版 .hbm。不会下载新模型或使用 CPU 模型替代。如果没有模型或存在多个无法区分的模型，会给出提示。

如果提示摄像头被占用，先退出原交互程序。若旧 dingdong 服务还在使用摄像头，可执行 sudo systemctl stop dingdong。本测试不会自动停止其他程序，也不会自动杀死进程。

## 推荐在同一个终端启动

```bash
cd /home/sunrise/dingdong_bpu_person
bash start_all.sh
```

统一入口会同时启动 BPU 检测和结果监视，输出都在当前终端。按一次 Ctrl+C 会停止整组程序。任一程序报错退出时，另一程序也会停止，避免只剩监视器持续显示零帧。启动阶段短暂显示零帧可能是模型仍在加载，持续为零时查看同一终端的启动错误。

相机参数仍可追加，例如 bash start_all.sh width:=800 height:=600 fps:=30。默认不带 --follow 的 start_all.sh 仍不连接 H60，不控制轮子或舵机。

## 可选分别启动 BPU 和监视

```bash
cd /home/sunrise/dingdong_bpu_person
bash start_person.sh
```

默认使用 /dev/video0、640x480、MJPEG、请求 30fps。摄像头实际帧率以监视程序为准。启动过程为 USB MJPEG 采集、地瓜 codec 解码为共享内存 NV12、BPU 人体检测和多目标跟踪，track_mode 设置为 1。没有网页、额外画面标注或 H60 控制节点。

启动日志应该显示相机、解码和 dingdong_person_bpu 节点，并出现 BPU/模型加载信息。若显示模型、编码格式或共享内存相关错误，保留完整输出，不必重装整个系统。

如果摄像头不支持默认格式，先在程序退出后执行 v4l2-ctl -d /dev/video0 --list-formats-ext，选择实际支持的 MJPG 分辨率。比如已知设备支持 800x600，可运行。

```bash
bash start_person.sh width:=800 height:=600 fps:=30
```

更换设备或指定模型可使用 camera:=/dev/video2 或 model_file:=绝对路径。自定义模型必须与当前 X5 软件和默认多任务模型类型配套。

## 第二个终端查看检测结果

新开一个 SSH 终端，连接同一个 X5，然后执行。

```bash
cd /home/sunrise/dingdong_bpu_person
bash monitor.sh
```

程序每秒报告相机消息帧率、检测输出帧率、人体数、跟踪 ID、人体框 [x, y, width, height] 和平均 BPU 推理耗时。它使用本机单调时钟计算到达帧率，不使用容易受开机时间跳变影响的消息时间戳。

站在摄像头前，先让镜头尽量看到完整人体，再左右移动和缓慢走动。关注人体数量与 ID 是否稳定。低机位如果只有小腿入镜，可能无法稳定检出完整人体。手和头也可能带相同 ID，监视程序只把 body 类型的框计为人体，不把手或头重复计数。

不要把稳定跟踪 ID 当作永久身份认证。目标长时间遮挡、离开画面或多人交叉后，ID 仍可能改变。此阶段仅验证检测和短期跟踪。

如需直接查看 ROS 消息，在第二个终端执行。

```bash
source /opt/tros/humble/setup.bash
ros2 topic echo /dingdong/bpu/persons --once
```

如果相机消息帧率较高而检测输出明显较低，继续检查推理与解码。如果两者都低，优先检查摄像头模式、光照、USB 和供电。不能仅凭 BPU 模型宣传的推理帧率判断实际整机帧率。

## 结束测试和恢复

使用 start_all.sh 时按一次 Ctrl+C。分别启动时在两个测试终端各按一次 Ctrl+C。然后可恢复原程序。

```bash
cd /home/sunrise/dingdong_dance_20261206
bash start_follow.sh --tts-engine deepseek --tts-voice tide --perf-log
```

本测试会设置摄像头格式。恢复原网球程序后，如果实际分辨率或视场变化，应重新核对距离标定。原 JSON 参数文件没有被修改。

## 验证范围

43 项本地测试通过，覆盖部署辅助、监视统计、统一入口、目标确认、不换人、消息与画面超时、拒绝原因保留、时间戳年龄统计、速度限制、近距离停车和 H60 控制退出。Python 文件已通过编译检查。原 BPU 检测已由现场日志确认约 30 帧/秒、约 10 至 14 毫秒推理和稳定 ID；车轮跟随尚未实机验证。

官方参考

- 人体检测和跟踪 https://d-robotics.github.io/tros_doc/boxs/body/mono2d_body_detection/
- 官方人体检测启动 https://github.com/D-Robotics/mono2d_body_detection/blob/develop/launch/mono2d_body_detection.launch.py
- USB 摄像头启动 https://github.com/D-Robotics/hobot_usb_cam/blob/develop/launch/hobot_usb_cam.launch.py
- 硬件解码启动 https://github.com/D-Robotics/hobot_codec/blob/develop/launch/hobot_codec_decode.launch.py
