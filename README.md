# DINGDONG 叮咚

面向亲子科普的实体 AI 伙伴，围绕人体自主追踪、视觉科普与语音交互进行开发。

- [HTML 项目简介](index.html)
- [500 字以内 AI Native 证明](AI_NATIVE.md)
- [完整交互部署说明](dingdong-dev/docs/TOUR_FULL.md)

## 最终代码

| 目录 | 内容 |
| --- | --- |
| dingdong-dev | X5 最终交互程序，含图片识别、本站问答、固定旅行台词、语音打断、双眼同步、灯光和开机服务 |
| dingdong-bpu-person | BPU 人体检测、ID 跟踪、低速跟随策略与摄像头时间戳修复 |
| H60-remote | 独立 H60 最终工程，保留运动与手柄输入，增加 S6 WS2812 灯光 |
| releases | 配套 H60 HEX 与编译日志 |

## 运行入口

交互程序部署到 X5 后，在 dingdong-dev 对应目录执行 `python3 prepare_tour.py --cache-voice --install-reference`，再执行 `bash start_tour.sh`。准备脚本保留已有动作配置，缺失时使用 defaults 中的预设配置。模型、Vosk、知识资料和账号密钥继续读取设备上的现有资源。通过实测后可运行 `sudo bash install_tour_service.sh` 安装开机服务。

人体模块在 dingdong-bpu-person 目录执行 `bash start_follow.sh --dry-run` 检查计划轮速，实车入口为 `bash start_follow.sh`。人体追踪与交互程序共用相机和串口，目前分开运行，尚未合并为一个同时执行的入口。

H60 工程入口为 H60-remote/Project/xproject.uvprojx，编译器为 Keil ARM Compiler 5.06 update 7。配套固件为 releases/h60_remote_tour_ws2812_s6_20261207.hex。

## AI 与控制分工

摄像头画面用于本地人体检测、动物分类和地标参考匹配。普通话语音经 Vosk 转为文字，固定旅行阶段由本地规则推进，成功识图后开放本站知识问答。大模型接收文字、已确认类别和最近对话，不接收原始图像，也不直接决定轮速。左右轮及舵机动作由受限的本地程序和 H60 固件执行。

## 验证记录

X5 交互代码通过 227 项自动测试，人体追踪模块通过 55 项辅助测试。H60 独立固件编译为 0 错误、0 警告。现场日志确认人体检测约 30 帧每秒、动物和东方明珠识别及问答、双眼协议同步状态和灯光指令应答。人体跟随具备独立实现，整机连续行走和长期稳定性仍需实车验收，不包含障碍物检测。

此快照不包含 API Key、Wi-Fi 密码、设备运行缓存和个人现场配置。第三方摄像头源码与图片保留各自许可证及署名，见对应目录。
