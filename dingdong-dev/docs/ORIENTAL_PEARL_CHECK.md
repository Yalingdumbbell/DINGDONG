# 东方明珠参考图登记与检查

当前动物模型不包含东方明珠类别。东方明珠通过现有参考图的 SIFT 特征和几何一致性判断。图库有图片文件，不代表它与这次打印照片相同，也不代表图像已经成功加载。本补丁登记与已提供 A4 打印页相同的照片，并输出加载及匹配诊断。

## 安装

上传 dingdong_remote_pearl_reference_20261207.zip 到 /home/sunrise，按 Ctrl+C 退出当前交互程序，然后执行。

```bash
python3 -m zipfile -e /home/sunrise/dingdong_remote_pearl_reference_20261207.zip /home/sunrise/dingdong_remote_20261206
cd /home/sunrise/dingdong_remote_20261206
python3 check_oriental_pearl.py --install-reference
```

此命令检查原 animal-guide/model 动物模型目录是否存在，把补丁中的打印版 JPG 新增为 landmarks/oriental-pearl/dingdong-print-lloyd-tudor.jpg，然后执行参考图自身匹配。不替换已有四张参考图。目标同名文件内容不同时会停止，不覆盖已有文件。自定义模型目录可追加 --model-dir 实际绝对路径。

看到“参考图自身匹配通过”后重新启动交互程序。

```bash
bash start_remote_demo.sh
```

启动日志会给出参考图目录、有效图数量和被跳过的文件。正常情况下，原四张均有效时会载入五张参考图。上传新参考图后必须重启，运行中的程序不会自动重新扫描图库。

## 查看结果

用这次提供的 A4 打印照片或对应 JPG 测试。东方明珠使用整幅画面匹配，动物中央绿框不是地标匹配范围。尽量让完整照片占据画面大部分区域，保持清楚、正对镜头，避免反光。

失败时，日志与预览会显示最佳参考图的匹配点数、几何一致点数和一致比例，或明确提示没有参考图、画面特征不足、几何验证失败、匹配区域过小。既有门槛保持不变，不强制把建筑图片认作东方明珠。另支持 .jpg、.jpeg、.png 和大小写扩展名，无法读取或特征不足的文件会明确列出。

自身匹配检查只确认参考图加载和算法能处理这张图，不代表实际打印纸在摄像头下已通过。若仍无法识别，请贴出检查命令的完整输出和展示照片时的几行识图结果，必要时再保存一帧拍摄画面。

191 项电脑端自动测试通过，新增测试覆盖空图库、图片扩展名、损坏图片、特征不足和匹配点不足诊断。本机没有 OpenCV，没有完成真实图像匹配测试，参考图自身匹配需要在 X5 上执行。H60、遥控、Tide 语音、舞蹈和现场配置不修改。

照片由 Lloyd Tudor 拍摄，使用 CC BY-SA 4.0，出处与授权附在 reference_assets/oriental-pearl-source.txt。照片与此前 A4 打印页内容一致。
