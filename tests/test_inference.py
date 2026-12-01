from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import threading
import time
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from sls.inference import BIREFNET_SHA256, BiRefNetBackend, apply_mask, segment, segment_png


class CutoutTests(unittest.TestCase):
    def fixture(self):
        frame = Image.new("RGB", (40, 30), "white")
        ImageDraw.Draw(frame).text((0, 0), "SIZE 86", fill="black")
        frame.putpixel((20, 20), (23, 117, 209))
        mask = Image.new("L", frame.size, 255)
        # An internal opening and a soft edge, with fabric touching every frame edge.
        ImageDraw.Draw(mask).rectangle((15, 10, 22, 15), fill=0)
        mask.putpixel((14, 10), 91)
        return frame, mask

    def test_png_preserves_pixels_soft_alpha_holes_and_edge_touching_labels(self):
        frame, mask = self.fixture()
        frame.info["source_identifier"] = "private fixture"
        for position in ("front", "label", "back"):
            with self.subTest(position=position):
                def backend(image, actual_position):
                    self.assertEqual(actual_position, position)
                    self.assertEqual(image.info, {})
                    self.assertEqual(image.mode, "RGB")
                    image.paste("red", (0, 0, image.width, image.height))
                    return mask

                with Image.open(BytesIO(segment_png(frame, position, backend))) as result:
                    self.assertEqual(result.format, "PNG")
                    self.assertEqual(result.mode, "RGBA")
                    self.assertEqual(result.size, frame.size)
                    self.assertEqual(result.convert("RGB").tobytes(), frame.tobytes())
                    self.assertEqual(result.getchannel("A").tobytes(), mask.tobytes())
                    self.assertEqual(result.getpixel((14, 10))[3], 91)
                    self.assertEqual(result.getpixel((17, 12))[3], 0)
                    self.assertEqual(result.getpixel((0, 0))[3], 255)
                    self.assertNotIn("source_identifier", result.info)
        self.assertEqual(frame.info["source_identifier"], "private fixture")

    def test_soft_mask_does_not_require_exact_zero_or_255(self):
        frame, _ = self.fixture()
        mask = Image.new("L", frame.size, 20)
        mask.putpixel((5, 5), 230)
        self.assertEqual(apply_mask(frame, mask).getchannel("A").tobytes(), mask.tobytes())

    def test_unusable_masks_have_retry_message(self):
        frame, _ = self.fixture()
        invalid = [None, [], object(), Image.new("RGB", frame.size), Image.new("L", (2, 2))]
        invalid.extend(Image.new("L", frame.size, fill) for fill in (0, 128, 255))
        for mask in invalid:
            with self.subTest(mask=mask), self.assertRaisesRegex(ValueError, "Retry"):
                segment(frame, "label", lambda image, position: mask)

    def test_failure_can_be_retried_without_changing_source(self):
        frame, mask = self.fixture()
        before = frame.tobytes()
        backend = Mock(side_effect=[RuntimeError("CUDA unavailable"), mask])
        with self.assertRaisesRegex(ValueError, "Retry.*CUDA unavailable"):
            segment(frame, "front", backend)
        self.assertEqual(segment(frame, "front", backend).getchannel("A").tobytes(), mask.tobytes())
        self.assertEqual(frame.tobytes(), before)

    def test_invalid_input_does_not_invoke_backend(self):
        backend = Mock()
        for frame, position in [(None, "front"), (Image.new("RGB", (0, 1)), "front"),
                                (Image.new("RGB", (2001, 2000)), "front"),
                                (Image.new("RGB", (1, 1)), "side")]:
            with self.subTest(position=position), self.assertRaises(ValueError):
                segment(frame, position, backend)
        backend.assert_not_called()

    def test_rgb_conversion_and_default_backend(self):
        frame, mask = self.fixture()
        for mode in ("L", "P", "RGBA"):
            source = frame.convert(mode)
            with patch("sls.inference.segmentation._birefnet", return_value=mask) as backend:
                result = segment(source, "back")
                backend.assert_called_once()
                self.assertEqual(result.convert("RGB").tobytes(), source.convert("RGB").tobytes())


class BiRefNetBackendTests(unittest.TestCase):
    def model(self):
        return Mock(metadata={"sha256": BIREFNET_SHA256})

    def test_lazy_preparation_reuses_model_for_all_positions(self):
        model = self.model()
        with patch("sls.inference.local.benchmark_models.create_birefnet", return_value=model) as factory:
            backend = BiRefNetBackend()
            factory.assert_not_called()
            for position in ("front", "label", "back"):
                backend(Image.new("RGB", (2, 2)), position)
            factory.assert_called_once()
            model.prepare.assert_called_once()
            self.assertEqual(model.call_count, 3)

    def test_failed_preparation_or_wrong_checkpoint_can_retry(self):
        for failure in (RuntimeError("CUDA unavailable"), None):
            bad = self.model()
            bad.prepare.side_effect = failure
            bad.metadata["sha256"] = "unapproved"
            good = self.model()
            with patch("sls.inference.local.benchmark_models.create_birefnet", side_effect=[bad, good]):
                backend = BiRefNetBackend()
                with self.assertRaises((ValueError, RuntimeError)):
                    backend(Image.new("RGB", (2, 2)), "front")
                backend(Image.new("RGB", (2, 2)), "front")
                good.prepare.assert_called_once()
                bad.assert_not_called()

    def test_concurrent_calls_initialize_once_and_serialize_gpu_work(self):
        active = 0
        maximum = 0
        state_lock = threading.Lock()

        def infer(frame, position):
            nonlocal active, maximum
            with state_lock:
                active += 1
                maximum = max(maximum, active)
            time.sleep(0.01)
            with state_lock:
                active -= 1

        model = self.model()
        model.side_effect = infer
        with patch("sls.inference.local.benchmark_models.create_birefnet", return_value=model) as factory:
            backend = BiRefNetBackend()
            with ThreadPoolExecutor(max_workers=3) as pool:
                list(pool.map(lambda position: backend(Image.new("RGB", (2, 2)), position),
                              ("front", "label", "back")))
            factory.assert_called_once()
            self.assertEqual(maximum, 1)


if __name__ == "__main__":
    unittest.main()
