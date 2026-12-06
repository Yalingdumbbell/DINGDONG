import importlib
import sys
import unittest
from unittest.mock import Mock, patch

import numpy as np

with patch.dict(sys.modules, {"cv2": Mock()}):
    guide = importlib.import_module("dingdong.animal_guide")


class AnimalClassifierTests(unittest.TestCase):
    def classifier(self, panda_score, other_score):
        classifier = guide.Classifier.__new__(guide.Classifier)
        classifier.crop_fraction = 0.65
        classifier.landmark = None
        classifier.groups = [None] * 1000
        classifier.groups[388] = "giant panda"
        classifier.label_names = [f"class {i}" for i in range(1000)]
        classifier.label_names[388] = "giant panda"
        scores = np.zeros(1000, dtype=np.float32)
        scores[388], scores[999] = panda_score, other_score
        classifier.net = Mock()
        classifier.net.forward.return_value = scores
        return classifier

    def recognize(self, classifier, threshold=0.65):
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        resized = np.zeros((224, 224, 3), dtype=np.uint8)
        with patch.object(guide.cv2, "resize", return_value=resized), \
                patch.object(guide.cv2, "cvtColor", return_value=resized):
            return classifier.recognize(image, threshold)

    def test_display_crop_matches_classifier_region(self):
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        square, x, y, side = guide.animal_square(image, 0.65)
        self.assertEqual((x, y, side), (164, 84, 312))
        self.assertEqual(square.shape, (312, 312, 3))
        self.assertTrue(np.shares_memory(square, image))

    def test_supported_panda_is_accepted_and_diagnostics_show_model_result(self):
        classifier = self.classifier(0.9, 0.1)
        animal, confidence = self.recognize(classifier)
        self.assertEqual(animal, "giant panda")
        self.assertAlmostEqual(confidence, 0.9)
        self.assertIn("giant panda", classifier.diagnostic)

    def test_low_confidence_is_explained_and_threshold_is_configurable(self):
        classifier = self.classifier(0.6, 0.4)
        self.assertIsNone(self.recognize(classifier)[0])
        self.assertIn("60.0%", classifier.diagnostic)
        self.assertEqual(self.recognize(classifier, 0.55)[0], "giant panda")

    def test_unsupported_object_is_not_forced_into_animal_class(self):
        classifier = self.classifier(0.1, 0.9)
        self.assertIsNone(self.recognize(classifier)[0])
        self.assertIn("class 999 90.0%", classifier.diagnostic)

    def test_landmark_still_uses_full_frame(self):
        classifier = self.classifier(0.1, 0.9)
        classifier.landmark = Mock()
        classifier.landmark.recognize.return_value = True
        self.assertEqual(self.recognize(classifier)[0], guide.LANDMARK)
        classifier.net.forward.assert_not_called()
