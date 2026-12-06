import json
from pathlib import Path
import tempfile
import unittest

from dingdong.ball_distance import BallDistance, select_candidates
from dingdong.core import Pose
from dingdong.follow_motion import FollowConfig, wheel_target


class BallDistanceTests(unittest.TestCase):
    def test_inverse_size_equation(self):
        model = BallDistance(reference_distance_mm=1000, reference_size=0.08)
        self.assertEqual(model.estimate(0.08), 1000)
        self.assertEqual(model.estimate(0.04), 2000)
        self.assertEqual(model.estimate(0.16), 500)
        self.assertEqual(model.estimate(64 / 800), model.estimate(128 / 1600))

    def test_uncalibrated_and_invalid_sizes(self):
        self.assertIsNone(BallDistance().estimate(0.08))
        model = BallDistance(reference_distance_mm=1000, reference_size=0.08)
        for size in (0, -0.1, float("nan"), float("inf")):
            self.assertIsNone(model.estimate(size))

    def test_atomic_save_and_load_preserve_tuning(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "distance.json"
            model = BallDistance.load(path)
            self.assertFalse(model.calibrated)
            model.stop_distance_mm = 800
            model.save_reference(path, 1000, 0.08)
            loaded = BallDistance.load(path)
            self.assertEqual(loaded.estimate(0.04), 2000)
            self.assertEqual(loaded.stop_distance_mm, 800)
            self.assertFalse(path.with_name(path.name + ".tmp").exists())
            path.write_text(json.dumps({"reference_distance_mm": 1000}), encoding="utf-8")
            with self.assertRaises(ValueError):
                BallDistance.load(path)

    def test_distance_drives_speed_and_out_of_range_stops(self):
        model = BallDistance(reference_distance_mm=1000, reference_size=0.08)
        config = FollowConfig(nod_degrees=0)
        self.assertEqual(wheel_target(0, 0.16, config, model), Pose(mask=0))
        self.assertEqual(wheel_target(0, 0.08, config, model), Pose(43, 43, mask=0))
        self.assertEqual(wheel_target(0, 0.05, config, model), Pose(60, 60, mask=0))
        self.assertEqual(wheel_target(0.5, 0.01, config, model), Pose(mask=0))
        self.assertEqual(wheel_target(0, 0.08, config, BallDistance()), Pose(mask=0))

    def test_acquire_at_centre_then_follow_motion_consistency(self):
        ball = [300, 200, 340, 240, 0.8]
        background = [0, 0, 40, 40, 0.8]
        self.assertEqual(select_candidates([background, ball], 640), [ball])
        moved = [320, 210, 360, 250, 0.8]
        distant = [450, 200, 490, 240, 0.8]
        tiny = [315, 215, 321, 221, 0.8]
        self.assertEqual(select_candidates([moved, distant, tiny], 640, ball[:4]), [moved])
