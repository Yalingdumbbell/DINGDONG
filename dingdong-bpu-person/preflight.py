"""Inspect installed TROS packages and camera before starting the test."""
import argparse
import os
from pathlib import Path
import platform
import subprocess

from person_tools import PACKAGES, find_model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", default="/dev/video0")
    parser.add_argument("--model-file", type=Path)
    args = parser.parse_args()
    try:
        from ament_index_python.packages import get_package_prefix, get_package_share_directory
        print("系统架构：", platform.machine())
        for name in PACKAGES:
            print(name, get_package_prefix(name))
        model = args.model_file or find_model(get_package_prefix("mono2d_body_detection"),
                                             get_package_share_directory("mono2d_body_detection"))
        if not model.is_file():
            raise FileNotFoundError("指定的 BPU 模型文件不存在")
        print("BPU 模型：", model)
        if os.environ.get("DINGDONG_CAMERA_TIMESTAMP_FIXED") == "1":
            print("相机时间戳修复版本已加载：", get_package_prefix("hobot_usb_cam"))
        camera = Path(args.camera)
        if not camera.exists():
            raise FileNotFoundError("摄像头不存在：" + args.camera)
        if not os.access(camera, os.R_OK | os.W_OK):
            raise PermissionError("当前用户无摄像头读写权限，请检查 video 用户组")
        try:
            result = subprocess.run(["fuser", args.camera], stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, timeout=3)
            if result.returncode == 0:
                raise RuntimeError("摄像头被其他程序占用。先退出 start_follow.sh 或停止正在使用摄像头的 dingdong 服务")
        except FileNotFoundError:
            pass
        print("检查通过。此测试不连接 H60，不会驱动车轮或舵机。")
    except Exception as exc:
        parser.exit(1, "检查未通过：" + str(exc) + "\n请保留完整输出，不必先运行 apt update。\n")


if __name__ == "__main__":
    main()
