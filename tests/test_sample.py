import unittest
from unittest.mock import Mock

from PIL import Image

from sls.inference import Prediction, predict, sample
from sls.workflow import edit, snap


class SampleReviewTests(unittest.TestCase):
    def test_review_keeps_white_fabric_and_reuses_cutout(self):
        backend = Mock(side_effect=predict)
        review = snap(sample()[0], backend)
        updated = edit(review, "top", [])
        self.assertIs(review.image, updated.image)
        self.assertEqual(updated.image.getpixel((150, 150)), (255, 255, 255, 255))
        self.assertEqual(updated.image.getpixel((0, 0))[3], 0)
        self.assertEqual(updated.original_colors, ("blue", "white"))
        backend.assert_called_once()

    def test_invalid_masks(self):
        frame, _ = sample()
        for size, fill in [(frame.size, 0), (frame.size, 255), ((2, 2), 0)]:
            backend = Mock(return_value=Prediction(Image.new("L", size, fill), "top", ()))
            with self.assertRaisesRegex(ValueError, "mask"):
                snap(frame, backend)

    def test_backend_mutation_preserves_frozen_source_pixels(self):
        frame, mask = sample()
        original = frame.tobytes()

        def backend(image):
            image.paste("red", (0, 0, image.width, image.height))
            return Prediction(mask, "t-shirt", ("blue", "white"))

        result = snap(frame, backend)
        self.assertEqual(result.image.convert("RGB").tobytes(), original)
        self.assertEqual(frame.tobytes(), original)

    def test_unrelated_upload_then_sample(self):
        with self.assertRaisesRegex(ValueError, "only the sample"):
            snap(Image.new("RGB", (320, 288)), predict)
        self.assertEqual(snap(sample()[0], predict).category, "t-shirt")
