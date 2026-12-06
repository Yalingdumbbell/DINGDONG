import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Item
import unittest

from person_tools import body_boxes, find_model, Metrics, model_default, source_age


def roi(kind="body", box=(10, 20, 100, 200)):
    x, y, w, h = box
    return Item(type=kind, confidence=0, rect=Item(x_offset=x, y_offset=y, width=w, height=h))


def message(*targets, perfs=()):
    return Item(targets=list(targets), perfs=list(perfs))


class PersonToolsTests(unittest.TestCase):
    def test_source_age_keeps_nanosecond_precision(self):
        msg = Item(header=Item(stamp=Item(sec=1796580181, nanosec=67_731_000)))
        self.assertAlmostEqual(source_age(msg, 1_796_580_181_694_150_977), 0.626419977)

    def test_source_age_does_not_hide_future_or_missing_timestamps(self):
        msg = Item(header=Item(stamp=Item(sec=10, nanosec=100_000_000)))
        self.assertAlmostEqual(source_age(msg, 10_000_000_000), -0.1)
        msg.header.stamp.sec = msg.header.stamp.nanosec = 0
        self.assertTrue(math.isinf(source_age(msg, 10_000_000_000)))

    def test_monitor_reports_camera_and_result_age_separately(self):
        metrics = Metrics(0)
        metrics.image(0.62)
        metrics.image(0.64)
        metrics.detection(message(), 0.9, 0.65)
        report = metrics.report(1)
        self.assertIn("相机时间戳年龄 630ms", report)
        self.assertIn("检测画面时间戳年龄 650ms", report)
        self.assertNotIn("时间戳年龄", metrics.report(2))
    def test_only_body_rois_count_when_hand_and_body_share_an_id(self):
        msg = message(Item(track_id=3, rois=[roi()]), Item(track_id=3, rois=[roi("hand")]),
                      Item(track_id=4, rois=[roi("head")]))
        self.assertEqual(body_boxes(msg), {3: (10, 20, 100, 200)})

    def test_multiple_persons_keep_their_distinct_ids(self):
        msg = message(Item(track_id=1, rois=[roi()]), Item(track_id=2, rois=[roi(box=(200, 10, 60, 90))]))
        self.assertEqual(sorted(body_boxes(msg)), [1, 2])

    def test_empty_and_invalid_rectangles_do_not_become_people(self):
        msg = message(Item(track_id=2, rois=[roi(box=(0, 0, 0, 30))]), Item(track_id=4, rois=[]))
        self.assertEqual(body_boxes(msg), {})

    def test_zero_confidence_field_still_allows_valid_official_roi(self):
        self.assertIn(1, body_boxes(message(Item(track_id=1, rois=[roi()]))))

    def test_arrival_rates_do_not_use_old_camera_wall_clock(self):
        metrics = Metrics(100)
        metrics.image()
        metrics.image()
        metrics.detection(message(Item(track_id=1, rois=[roi()])), 100.8)
        report = metrics.report(101)
        self.assertIn("相机消息 2.0 帧/秒", report)
        self.assertIn("检测输出 1.0 帧/秒", report)
        self.assertIn("人体 1 个", report)

    def test_old_detection_is_not_reported_as_a_current_person(self):
        metrics = Metrics(0)
        metrics.detection(message(Item(track_id=1, rois=[roi()])), 0)
        report = metrics.report(2)
        self.assertIn("人体 0 个", report)
        self.assertIn("等待新检测消息", report)

    def test_empty_new_frame_clears_old_person(self):
        metrics = Metrics(0)
        metrics.detection(message(Item(track_id=1, rois=[roi()])), 0.1)
        metrics.detection(message(), 0.2)
        self.assertIn("人体 0 个", metrics.report(0.3))

    def test_reports_only_finite_inference_times(self):
        metrics = Metrics(0)
        metrics.detection(message(perfs=[Item(type="infer", time_ms_duration=10),
                                         Item(type="infer", time_ms_duration=math.nan),
                                         Item(type="preprocess", time_ms_duration=90)]), 0.5)
        self.assertIn("平均 BPU 推理 10.0ms", metrics.report(1))
        self.assertNotIn("平均 BPU 推理", metrics.report(2))

    def test_reads_default_model_without_executing_installed_launch(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text('raise RuntimeError("must not execute")\n'
                            'DeclareLaunchArgument("kps_model_file_name", '
                            'default_value=TextSubstitution(text="config/body.hbm"))', encoding="utf-8")
            self.assertEqual(model_default(path), "config/body.hbm")

    def test_matches_bin_model_from_installed_version(self):
        with TemporaryDirectory() as folder:
            prefix = Path(folder)
            share = prefix / "share/mono2d_body_detection"
            (share / "launch").mkdir(parents=True)
            (share / "launch/mono2d_body_detection.launch.py").write_text(
                'DeclareLaunchArgument("kps_model_file_name", default_value="config/body.bin")', encoding="utf-8")
            model = prefix / "lib/mono2d_body_detection/config/body.bin"
            model.parent.mkdir(parents=True)
            model.write_bytes(b"test")
            self.assertEqual(find_model(prefix, share), model.resolve())

    def test_falls_back_only_to_unambiguous_matching_model(self):
        with TemporaryDirectory() as folder:
            prefix = Path(folder)
            share = prefix / "share/mono2d_body_detection"
            model = prefix / "lib/mono2d_body_detection/config/multitask_body_head_face_hand_kps_960x544.hbm"
            model.parent.mkdir(parents=True)
            model.write_bytes(b"test")
            self.assertEqual(find_model(prefix, share), model.resolve())
            model.with_suffix(".bin").write_bytes(b"test")
            with self.assertRaises(ValueError):
                find_model(prefix, share)

    def test_missing_model_is_reported_instead_of_using_cpu(self):
        with TemporaryDirectory() as folder:
            with self.assertRaises(FileNotFoundError):
                find_model(Path(folder), Path(folder) / "share")
