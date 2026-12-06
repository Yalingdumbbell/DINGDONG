import importlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

with patch.dict(sys.modules, {"cv2": Mock()}):
    guide = importlib.import_module("dingdong.animal_guide")


class LandmarkDiagnosticsTests(unittest.TestCase):
    def test_missing_directory_explains_absent_references(self):
        with tempfile.TemporaryDirectory() as directory:
            matcher = guide.LandmarkMatcher(Path(directory) / "missing")
            self.assertFalse(matcher.recognize(np.zeros((10, 10, 3))))
        self.assertIn("载入 0 张", matcher.diagnostic)
        self.assertIn("重启程序", matcher.diagnostic)

    def test_common_image_extensions_are_loaded_case_insensitively(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("one.JPG", "two.jpeg", "three.PNG", "license.txt"):
                (root / name).write_bytes(b"test")
            with patch.object(guide.cv2, "imread", return_value=np.zeros((10, 10, 3))) as read, \
                    patch.object(guide.LandmarkMatcher, "features", return_value=([Mock()] * 12, np.ones((12, 128)))):
                matcher = guide.LandmarkMatcher(root)
            self.assertEqual(len(matcher.references), 3)
            self.assertEqual(read.call_count, 3)
            self.assertIn("载入 3 张", matcher.load_diagnostic)

    def test_unreadable_and_featureless_references_are_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "bad.jpg").write_bytes(b"broken")
            (root / "blank.jpg").write_bytes(b"blank")
            with patch.object(guide.cv2, "imread", side_effect=[None, np.zeros((10, 10, 3))]), \
                    patch.object(guide.LandmarkMatcher, "features", return_value=([], None)):
                matcher = guide.LandmarkMatcher(root)
            self.assertIn("读取失败", matcher.load_diagnostic)
            self.assertIn("特征不足", matcher.load_diagnostic)
            self.assertEqual(len(matcher.references), 0)

    def test_insufficient_matches_are_reported_without_relaxing_acceptance(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tower.jpg").write_bytes(b"test")
            with patch.object(guide.cv2, "imread", return_value=np.zeros((10, 10, 3))), \
                    patch.object(guide.LandmarkMatcher, "features", return_value=([Mock()] * 12, np.ones((12, 128)))):
                matcher = guide.LandmarkMatcher(root)
                matcher.matcher = Mock()
                matcher.matcher.knnMatch.return_value = [
                    [SimpleNamespace(distance=.1, queryIdx=i, trainIdx=i), SimpleNamespace(distance=1)]
                    for i in range(8)]
                with patch.object(guide.cv2, "findHomography") as geometry:
                    self.assertFalse(matcher.recognize(np.zeros((10, 10, 3))))
                geometry.assert_not_called()
            self.assertIn("匹配点 8/12", matcher.diagnostic)
