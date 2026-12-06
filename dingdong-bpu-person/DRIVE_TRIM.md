# 人体跟随直行补偿

两轮都能转但向右偏，通常是左侧有效行进速度更高或右侧阻力更大，也可能与轮径、地面和支撑轮有关。需要对照测试，不能仅凭偏航方向断定电机或编码器故障。

当前 H60 工程已有编码器速度闭环，但固件会先等待两侧编码器方向确认。诊断日志会同时显示目标轮速与编码器反馈，帮助判断是否需要检查反馈方向、供电或机械阻力。Python 侧的补偿只作为现场调直线的接口，不替代底层标定。

## 先做两秒对照

退出跟随，在空旷的同一块平地执行。

```bash
cd /home/sunrise/dingdong_dance_20261206
python3 -m dingdong.cli --port /dev/ttyACM0 hold --left 54 --right 60 --seconds 2
```

这是左轮指令降低 10% 的对照测试，不是已验证的最终参数。记录更直、仍向右偏或改向左偏，并和左右均为 60 的结果比较。

## 安装补偿接口

将 dingdong_person_drive_trim_20261207.zip 上传到 /home/sunrise/。退出跟随后执行。

```bash
python3 -m zipfile -e /home/sunrise/dingdong_person_drive_trim_20261207.zip /home/sunrise/dingdong_bpu_person
cd /home/sunrise/dingdong_bpu_person
```

补丁保留已编译的相机修复和所有现场参数，不需要重新烧录或编译。默认补偿仍是左右 1.0，安装本身不改变车轮目标。

如果对照测试确认左 54、右 60 更直，可以设置。

```bash
python3 set_drive_trim.py --left 0.9 --right 1.0
bash start_follow.sh
```

只更新 person_follow_config.json 中的 left_speed_scale 和 right_speed_scale，其他参数保持原值，并自动备份原文件。补偿只用于直线前进，原地转向保持原策略。范围为 0.7 到 1.0，只允许降低一侧目标，不自动提高另一侧速度。

若降低 10% 后变成左偏，可在退出程序后改为左 0.95、右 1.0 再测试。恢复无补偿可设置左 1.0、右 1.0。

新日志包括 H60 接受状态、编码器反馈轮速及非零指令连续时间。单次启动反馈为零不代表故障，持续非零目标下的多次测速更有参考价值。不同速度和负载下仍需复测，固定比例不能保证所有地面都完全直行。

49 项本地测试通过，覆盖默认兼容、补偿范围、前进补偿、转向与停车保持原样、配置保留和原参数备份。尚未在用户实车验证补偿值。
