"""Install the supplied print reference explicitly and run an on-X5 self-check."""
import argparse
from hashlib import sha256
from pathlib import Path
import shutil
import sys

for dependency in (Path.home() / "animal-guide/.dialogue-deps", Path.home() / "tennis-guide/.deps"):
    if dependency.is_dir():
        sys.path.append(str(dependency))

import cv2
from dingdong.animal_guide import LandmarkMatcher


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=Path.home() / "animal-guide/model")
    parser.add_argument("--install-reference", action="store_true")
    args = parser.parse_args()
    model_dir = args.model_dir.expanduser().resolve()
    if not (model_dir / "squeezenet1.1-7.onnx").is_file():
        parser.error(f"请指定实际使用的模型目录，当前没有找到动物模型：{model_dir}")
    reference = Path(__file__).resolve().parent / "reference_assets/oriental-pearl-reference.jpg"
    target_dir = model_dir / "landmarks/oriental-pearl"
    target = target_dir / "dingdong-print-lloyd-tudor.jpg"
    if args.install_reference:
        if not reference.is_file():
            parser.error(f"补丁中的参考图缺失：{reference}")
        if target.exists() and sha256(target.read_bytes()).digest() != sha256(reference.read_bytes()).digest():
            parser.error(f"同名参考图内容不同，已保留原文件：{target}")
        target_dir.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copyfile(reference, target)
        print(f"打印版参考图已登记：{target}")
    matcher = LandmarkMatcher(target_dir)
    print(matcher.load_diagnostic)
    print("有效参考图：", "、".join(matcher.reference_names) or "无")
    if not matcher.references:
        raise SystemExit("参考图没有加载，无法识别东方明珠。")
    if target.is_file():
        image = cv2.imread(str(target))
        if image is None or not matcher.recognize(image):
            print(matcher.diagnostic)
            raise SystemExit("参考图自身匹配未通过，请保留完整输出。")
        print("参考图自身匹配通过。这只确认加载与匹配流程，纸质照片仍需摄像头实测。")
        print(matcher.diagnostic)
    print("如交互程序正在运行，请退出后重启，以加载新参考图。")


if __name__ == "__main__":
    main()
