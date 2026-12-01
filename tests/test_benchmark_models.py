import unittest

import numpy as np
from PIL import Image

from sls.inference.local.benchmark_models import normalize, probability_mask
from benchmarks.compare_models import percentile95


class ModelProcessingTests(unittest.TestCase):
    def test_normalization_handles_black_image(self):
        tensor = normalize(Image.new("RGB", (17, 11)), 320)
        self.assertEqual((1, 3, 320, 320), tensor.shape)
        self.assertEqual(np.float32, tensor.dtype)
        self.assertTrue(np.isfinite(tensor).all())

    def test_probability_mask_preserves_alignment_and_range(self):
        mask = probability_mask(np.array([[0.0, 0.25], [0.5, 1.0]]), (17, 11))
        self.assertEqual((17, 11), mask.size)
        self.assertEqual("L", mask.mode)
        self.assertEqual((0, 255), mask.getextrema())

    def test_invalid_predictions_fail_explicitly(self):
        for prediction in (np.ones((2, 2)), np.array([[0, np.nan], [1, 2]]), np.zeros((2, 2, 2))):
            with self.subTest(prediction=prediction), self.assertRaises(ValueError):
                probability_mask(prediction, (17, 11))

    def test_percentile_uses_nearest_rank(self):
        self.assertIsNone(percentile95([]))
        self.assertEqual(95, percentile95(list(range(1, 101))))
        self.assertEqual(2, percentile95([1, 2]))


if __name__ == "__main__":
    unittest.main()
