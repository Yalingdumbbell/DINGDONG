# 车轮不转时的诊断

用户实机日志大部分是已靠近、确认帧不足或目标丢失，均计划发送零轮速。只有一小段左轮 30、右轮 -30，随后因目标丢失停车。仅凭这一段无法确定电机故障，也不能确定持续前进是否生效。

## 先独立测试电机

退出所有跟随与串口测试程序，把轮子离地。在 X5 执行下面命令，只运行两秒。

```bash
cd /home/sunrise/dingdong_dance_20261206
python3 -m dingdong.cli --port /dev/ttyACM0 hold --left 60 --right 60 --seconds 2
```

记录两轮是否转动和 ARM 输出。该测试不依赖人体检测，用来区分跟随条件没有持续满足和电机控制问题。不要和人体跟随同时运行，两个程序会争用串口。

## 诊断补丁

将 dingdong_person_motor_diagnostics_20261207.zip 上传到 /home/sunrise/，退出原跟随后执行。

```bash
python3 -m zipfile -e /home/sunrise/dingdong_person_motor_diagnostics_20261207.zip /home/sunrise/dingdong_bpu_person
cd /home/sunrise/dingdong_bpu_person
bash start_follow.sh
```

不需要重新编译相机，也不修改现场参数。新日志同时报告计划轮速、H60 的 status/mode、编码器反馈轮速和非零指令持续时间。当前 H60 固件的 ACK 轮速字段来自 Robot_ReadSpeed，代表编码器测速，不能把成功 ACK 当作车轮已经转动。

H60 status=0、mode=1 表示控制指令被接受。若计划速度持续非零但编码器反馈长期为零，继续检查低速起转、供电、驱动及编码器。单次刚启动时的零反馈不能作为故障结论。

如果日志仍是保持停车，先让画面只有目标本人，站在中心并退远。默认人体框宽度占比低于 0.300 才恢复前进，达到 0.340 停车，目标丢失后也要重新确认。此阈值没有精确的米数含义。

45 项本地测试通过。诊断补丁没有改变速度、目标锁定、丢失停车、时间戳和 H60 超时保护。
