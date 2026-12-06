# 遥控版照片口令修复

现场日志中“张 照片”和“叮咚 就是 是 什么 动物 呀”被分配为 knowledge，程序没有执行摄像头识图。第二版保留照片类口令，增加对“这”“是”“就是”等词语的有限重复容忍，兼容现场原句，以及“这是是什么动物”等近似表达。带有具体动物名称的知识问题和普通摄影问题继续进入问答。

问答提示增加实体摄像头说明。大模型只接收本地识别类别和文字，不接收图片像素。未识别时应提示把图片对准镜头并说“看看这个”，不应要求上传图片。提示同时说明“京东”和“丁冬”可能是唤醒词误识别。

## 更新到当前 remote 目录

上传 dingdong_remote_photo_fix_v2_20261207.zip 到 /home/sunrise，先按 Ctrl+C 退出交互程序，然后执行。

```bash
python3 -m zipfile -e /home/sunrise/dingdong_remote_photo_fix_v2_20261207.zip /home/sunrise/dingdong_remote_20261206
cd /home/sunrise/dingdong_remote_20261206
bash start_remote_demo.sh
```

本包只替换 dingdong/animal_dialogue.py 和 dingdong/knowledge.py，并附上此说明。不修改 H60、底盘控制、启动脚本、现场 JSON 配置和语音模块。

把一张支持的动物图片放在镜头中央，说“看看这个”或“看这张照片”。终端应先出现“匹配指令：animal”，然后出现“识图结果”。介绍完成后再追问。如果日志显示 animal 但结果未通过，需要进一步检查图片清晰度、位置、类别和识别分数。本次现场日志没有进入识别流程，还无法判断实际分类效果。

支持的动物沿用原程序，包括狗、猫、狮子、老虎、大象、大熊猫、小熊猫、斑马、王企鹅和棉尾兔。东方明珠需要原 animal-guide/model/landmarks/oriental-pearl 中的有效 JPG 参考图。并非任意照片都能识别。

## 检查从原目录继承的配置

现场提示眼睛尚未配置，说明新目录缺少有效双眼设备配置。先检查原目录和当前目录中的配置文件。若原目录配置可用，下面命令只补充当前目录缺失的文件，不覆盖已经存在的文件。

```bash
cd /home/sunrise/dingdong_remote_20261206
cp -n /home/sunrise/dingdong_dance_20261206/eye_config.json ./eye_config.json
cp -n /home/sunrise/dingdong_dance_20261206/dance_config.json ./dance_config.json
```

源文件不存在时应先确认原目录的位置。若当前 eye_config.json 已存在但设备列表为空，需要核对后再恢复有效配置。配置保存后重启生效。

183 项本地自动测试通过。照片类口令、语音短句分配、重复字及常见指代误识别、本地识别入口和摄像头问答提示已有测试。实际摄像头分类与现场语音效果仍需 X5 验证。
