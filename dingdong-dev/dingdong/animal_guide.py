"""Classify one animal photo at a time and play a Mandarin introduction."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import time

import cv2
import numpy as np

from .speech import Commentary, describe_error, speak


ANIMALS = {
    "dog": "这是狗。狗的嗅觉很灵敏，经过训练可以帮助人们搜救，也可以为视障人士引路。",
    "cat": "这是猫。猫的胡须可以感知附近物体，帮助它在光线较暗的地方活动。",
    "lion": "这是狮子。狮子是少数经常群居的猫科动物，通常以狮群为单位生活。",
    "tiger": "这是老虎。老虎身上的条纹有助于它在林地和草丛中隐藏。每只老虎的条纹图案都不同。",
    "elephant": "这是大象。象鼻既能用来呼吸和闻气味，也能卷起食物，还可以把水送进嘴里。",
    "giant panda": "这是大熊猫。大熊猫主要吃竹子。它前掌特化的腕骨像一根拇指，可以帮助握住竹子。",
    "red panda": "这是小熊猫。小熊猫善于爬树，长长的尾巴能帮助它保持平衡，寒冷时也可以用来保暖。",
    "zebra": "这是斑马。每只斑马的黑白条纹图案都有差异。研究发现，条纹能够减少部分叮咬昆虫落在身上。",
    "king penguin": "这是王企鹅。王企鹅不会飞，却很擅长游泳和潜水。亲鸟会轮流用脚托住蛋，并用腹部的皮褶保温。",
    "rabbit": "这是兔子。兔子的门齿会持续生长，平时咀嚼植物有助于磨耗牙齿。",
}
LANDMARK = "oriental pearl tower"
SUBJECTS = {
    **ANIMALS,
    LANDMARK: "这是上海的东方明珠塔。它在黄浦江边，有四百六十八米高。你看，塔上圆圆的球体像一串珍珠。",
}
SYNSETS = {
    "n02129165": "lion",
    "n02129604": "tiger",
    "n02504013": "elephant",
    "n02504458": "elephant",
    "n02510455": "giant panda",
    "n02509815": "red panda",
    "n02391049": "zebra",
    "n02056570": "king penguin",
    "n02325366": "rabbit",
}
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def animal_square(image, fraction=1.0):
    height, width = image.shape[:2]
    side = max(1, round(min(width, height) * fraction))
    x, y = (width - side) // 2, (height - side) // 2
    return image[y:y + side, x:x + side], x, y, side


class LandmarkMatcher:
    def __init__(self, directory):
        self.detector = cv2.SIFT_create(nfeatures=600)
        self.matcher = cv2.BFMatcher(cv2.NORM_L2)
        self.references = []
        self.reference_names = []
        self.skipped = []
        for path in sorted(directory.glob("*")):
            if not path.is_file() or path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                continue
            photo = cv2.imread(str(path))
            if photo is None:
                self.skipped.append(path.name + " 读取失败")
                continue
            points, descriptors = self.features(photo)
            if descriptors is not None and len(points) >= 12:
                self.references.append((points, descriptors))
                self.reference_names.append(path.name)
            else:
                self.skipped.append(path.name + " 特征不足12个")
        self.load_diagnostic = f"东方明珠参考图目录 {directory}，载入 {len(self.references)} 张"
        if self.skipped:
            self.load_diagnostic += "，跳过 " + "、".join(self.skipped)
        self.diagnostic = self.load_diagnostic

    def features(self, image):
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        scale = min(1, 640 / max(gray.shape))
        if scale < 1:
            gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        return self.detector.detectAndCompute(gray, None)

    def recognize(self, image):
        if not self.references:
            self.diagnostic = self.load_diagnostic + "，请先放入有效参考图并重启程序"
            return False
        points, descriptors = self.features(image)
        if descriptors is None or len(points) < 12:
            self.diagnostic = f"东方明珠画面特征不足12个，当前 {len(points)} 个"
            return False
        best = (-1, -1)
        self.diagnostic = f"东方明珠参考图 {len(self.references)} 张，未通过匹配"
        for index, (reference_points, reference_descriptors) in enumerate(self.references):
            nearest = self.matcher.knnMatch(reference_descriptors, descriptors, k=2)
            pairs = [pair[0] for pair in nearest if len(pair) == 2 and pair[0].distance < 0.72 * pair[1].distance]
            summary = f"东方明珠 {self.reference_names[index]}，匹配点 {len(pairs)}/12"
            if (0, len(pairs)) > best:
                best = (0, len(pairs))
                self.diagnostic = summary
            # A planar photo should preserve a consistent projective mapping.
            if len(pairs) < 12:
                continue
            source = np.float32([reference_points[pair.queryIdx].pt for pair in pairs])
            target = np.float32([points[pair.trainIdx].pt for pair in pairs])
            _, mask = cv2.findHomography(source, target, cv2.RANSAC, 4.0)
            if mask is None:
                if (0, len(pairs)) == best:
                    self.diagnostic = summary + "，几何验证失败"
                continue
            inliers = mask.ravel().astype(bool)
            count = np.count_nonzero(inliers)
            summary += f"，几何一致点 {count}/12，一致比例 {count / len(pairs):.0%}"
            if (count, len(pairs)) > best:
                best = (count, len(pairs))
                self.diagnostic = summary
            if count >= 12 and count / len(pairs) >= 0.5:
                hull = cv2.convexHull(target[inliers])
                height, width = image.shape[:2]
                short_side = min(height, width) * min(1, 640 / max(height, width))
                if cv2.contourArea(hull) >= 0.005 * short_side ** 2:
                    self.diagnostic = summary + "，匹配成功"
                    return True
                if (count, len(pairs)) == best:
                    self.diagnostic = summary + "，匹配区域过小"
        return False


class Classifier:
    def __init__(self, model_dir, crop_fraction=1.0):
        if not 0.25 <= crop_fraction <= 1:
            raise ValueError("Animal crop fraction must be 0.25..1")
        self.crop_fraction = crop_fraction
        self.diagnostic = "等待识图"
        lines = (model_dir / "synset.txt").read_text().splitlines()
        labels = [line.split()[0] for line in lines]
        self.label_names = [line.split(maxsplit=1)[-1] for line in lines]
        if len(labels) != 1000 or labels[151] != "n02085620" or labels[281] != "n02123045":
            raise ValueError("Expected the ONNX Model Zoo ImageNet synset.txt")
        self.groups = [SYNSETS.get(label) for label in labels]
        self.groups[151:269] = ["dog"] * 118
        self.groups[281:286] = ["cat"] * 5
        self.net = cv2.dnn.readNetFromONNX(str(model_dir / "squeezenet1.1-7.onnx"))
        directory = model_dir / "landmarks" / "oriental-pearl"
        self.landmark = LandmarkMatcher(directory)
        print(self.landmark.load_diagnostic, flush=True)

    def recognize(self, image, threshold):
        if self.landmark is not None and self.landmark.recognize(image):
            self.diagnostic = f"东方明珠参考图匹配成功；{self.landmark.diagnostic}"
            return LANDMARK, None
        square, _, _, _ = animal_square(image, self.crop_fraction)
        resized = cv2.resize(square, (224, 224))
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32) / 255
        self.net.setInput(((rgb - MEAN) / STD).transpose(2, 0, 1)[None])
        scores = self.net.forward().reshape(-1)
        if scores.size != len(self.groups) or not np.isfinite(scores).all():
            raise ValueError("Unexpected ImageNet model output")
        if np.min(scores) < 0 or not np.isclose(scores.sum(), 1, atol=1e-3):
            scores = np.exp(scores - np.max(scores))
            scores /= scores.sum()
        animal = self.groups[int(np.argmax(scores))]
        top = np.argsort(scores)[-5:][::-1]
        self.diagnostic = " | ".join(f"{self.label_names[index]} {scores[index]:.1%}" for index in top)
        self.diagnostic += f"；接受门槛 {threshold:.0%}"
        if self.landmark is not None:
            self.diagnostic = f"{self.landmark.diagnostic}；动物模型 {self.diagnostic}"
        if animal is None:
            return None, 0.0
        confidence = float(sum(score for score, group in zip(scores, self.groups) if group == animal))
        return (animal if confidence >= threshold else None), confidence


def recording_for(args, animal):
    path = args.model_dir / "audio" / (animal.replace(" ", "-") + ".wav")
    return path if path.is_file() else None


def camera_loop(args, classifier):
    source = int(args.camera) if args.camera.isdecimal() else args.camera
    capture = cv2.VideoCapture(source, cv2.CAP_V4L2)
    commentary = Commentary(args.audio_device, lambda message: print(message, file=sys.stderr))
    candidate = announced = None
    consecutive = 0
    next_check = 0.0
    label = "Show one animal picture inside the square"
    try:
        if not capture.isOpened():
            raise ValueError(f"Cannot open camera {args.camera}")
        while True:
            ok, frame = capture.read()
            if not ok:
                raise ValueError(f"Cannot read frames from {args.camera}")
            now = time.monotonic()
            if now >= next_check:
                animal, confidence = classifier.recognize(frame, args.threshold)
                next_check = now + 0.4
                consecutive = consecutive + 1 if animal == candidate else 1
                candidate = animal
                label = display_label(animal, confidence)
                if consecutive >= 4 and candidate != announced:
                    if candidate is None or args.mute or commentary.announce(
                        SUBJECTS[candidate], recording_for(args, candidate)
                    ):
                        announced = candidate
                        if announced:
                            print(SUBJECTS[announced], flush=True)
            if args.no_preview:
                continue
            h, w = frame.shape[:2]
            side = min(h, w)
            left, top = (w - side) // 2, (h - side) // 2
            cv2.rectangle(frame, (left, top), (left + side - 1, top + side - 1), (30, 210, 40), 2)
            cv2.putText(frame, label, (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (30, 210, 40), 2)
            cv2.imshow("Animal Picture Guide", frame)
            if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                break
            if cv2.getWindowProperty("Animal Picture Guide", cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        capture.release()
        if not args.no_preview:
            cv2.destroyAllWindows()


def display_label(subject, confidence):
    if subject == LANDMARK:
        return "Oriental Pearl Tower"
    if subject is not None:
        return f"{subject}: {confidence:.0%}"
    return "No supported subject recognized"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--camera", help="V4L2 device path or index")
    source.add_argument("--image", type=Path, help="Classify a saved animal photo")
    parser.add_argument("--model-dir", type=Path, default=Path.home() / "animal-model")
    parser.add_argument("--audio-device", default=os.environ.get("DINGDONG_AUDIO_DEVICE", "default"))
    parser.add_argument("--threshold", type=float, default=0.65)
    parser.add_argument("--mute", action="store_true")
    parser.add_argument("--no-preview", action="store_true", help="Run camera recognition without a desktop")
    args = parser.parse_args()
    if not 0 < args.threshold <= 1:
        parser.error("--threshold must be between 0 and 1")
    try:
        classifier = Classifier(args.model_dir)
        if args.image is None:
            camera_loop(args, classifier)
            return
        image = cv2.imread(str(args.image))
        if image is None:
            raise ValueError(f"Cannot read image {args.image}")
        animal, confidence = classifier.recognize(image, args.threshold)
        if animal is None:
            print("未识别到支持的动物或地标。")
            return
        print(f"{display_label(animal, confidence)}\n{SUBJECTS[animal]}", flush=True)
        if not args.mute:
            speak(SUBJECTS[animal], args.audio_device, recording_for(args, animal))
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, cv2.error, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Animal guide failed: {describe_error(exc)}\n")


if __name__ == "__main__":
    main()
