# 问好顺序修复

现场“你好 叮咚”被忽略，是因为旧规则只支持称呼在前或不带称呼，没有支持称呼在后。现已同时支持“叮咚你好”“你好叮咚”“您好叮咚”“叮咚您好”“你好呀叮咚”等常见说法，并同步补充开场限定语音词表。不会将“你好叮咚是什么意思”等讨论用语误当作问好。

上传 dingdong_remote_tour_greeting_fix_20261207.zip 到 /home/sunrise。退出当前程序，开机服务运行时先执行 sudo systemctl stop dingdong-tour，再执行。

```bash
python3 -m zipfile -e /home/sunrise/dingdong_remote_tour_greeting_fix_20261207.zip /home/sunrise/dingdong_remote_20261206
cd /home/sunrise/dingdong_remote_20261206
bash start_tour.sh
```

已有开机服务也可在更新后用 sudo systemctl start dingdong-tour 启动，不和手动入口同时运行。

修复用于剧本中接收问好的阶段，后续出发、识图、感谢切站、两次确认和舞蹈三色灯规则保持原样。缓存中的固定问好台词继续使用。

227 项自动测试通过，实际语音收音仍需现场确认。H60、双眼 IP、灯光与现场配置保持不变。
