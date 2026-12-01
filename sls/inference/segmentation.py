"""Local garment segmentation and the deterministic A4-5 sample backend."""

from dataclasses import dataclass
from io import BytesIO
from threading import Lock

from PIL import Image, ImageDraw

from sls.provider_errors import ProviderError


BIREFNET_SHA256 = "58f621f00f5d756097615970a88a791584600dcf7c45b18a0a6267535a1ebd3c"


class BiRefNetBackend:
    """Lazily prepare one local CUDA session and serialize its GPU calls."""

    def __init__(self):
        self._model = None
        self._lock = Lock()

    @property
    def loaded(self):
        return self._model is not None

    @property
    def timings(self):
        return dict(self._model.timings) if self.loaded else {}

    def prepare(self):
        with self._lock:
            if self._model is None:
                from sls.inference.local.benchmark_models import create_birefnet

                model = create_birefnet()
                model.prepare()
                if model.metadata["sha256"] != BIREFNET_SHA256:
                    raise ValueError("The BiRefNet checkpoint differs from the approved checkpoint.")
                self._model = model

    def __call__(self, frame, position):
        self.prepare()
        with self._lock:
            return self._model(frame, position)


birefnet = BiRefNetBackend()


def apply_mask(frame, mask):
    """Copy source RGB pixels and use the aligned grayscale mask verbatim as alpha."""
    if mask is None:
        raise ValueError("No garment mask returned. Retry or retake the photo.")
    if not isinstance(mask, Image.Image) or mask.mode != "L" or mask.size != frame.size:
        raise ValueError("The mask is unusable or misaligned. Retry or retake the photo.")
    low, high = mask.getextrema()
    if low == high:
        raise ValueError("The mask is empty or uniform. Retry or retake the photo.")
    cutout = frame.convert("RGBA")
    cutout.info.clear()
    cutout.putalpha(mask)
    return cutout


def segment(frame, position, backend=None):
    """Segment one frozen view into a native-size RGBA image without changing its RGB."""
    from sls.workflow import POSITIONS

    if position not in POSITIONS:
        raise ValueError("Choose a front, label or back position.")
    if not isinstance(frame, Image.Image) or frame.width < 1 or frame.height < 1:
        raise ValueError("Use a nonempty source image.")
    if frame.width * frame.height > 4_000_000:
        raise ValueError("Use an image of at most 4 megapixels.")
    frozen = frame.convert("RGB")
    frozen.info.clear()
    adapter = birefnet if backend is None else backend
    try:
        # Adapters receive a disposable copy so mutation cannot change saved pixels.
        mask = adapter(frozen.copy(), position)
    except ProviderError:
        raise
    except Exception as error:
        raise ValueError(f"Garment processing failed. Retry or retake the photo. {error}") from error
    return apply_mask(frozen, mask)


def segment_png(frame, position, backend=None):
    """Return a complete transparent PNG, ready for the caller's persistence boundary."""
    cutout = segment(frame, position, backend)
    output = BytesIO()
    cutout.save(output, format="PNG")
    return output.getvalue()


@dataclass
class Prediction:
    mask: Image.Image
    category: str
    colors: tuple[str, ...]


def sample():
    size = (320, 288)
    mask = Image.new("L", size)
    outline = [(104, 42), (62, 60), (24, 113), (69, 139), (88, 117),
               (88, 249), (232, 249), (232, 117), (251, 139), (296, 113),
               (258, 60), (216, 42), (186, 54), (134, 54)]
    ImageDraw.Draw(mask).polygon(outline, fill=255)
    fabric = Image.new("RGB", size, "#346aa2")
    ImageDraw.Draw(fabric).rectangle((0, 141, 320, 160), fill="white")
    frame = Image.new("RGB", size, "#efe4d4")
    frame.paste(fabric, mask=mask)
    return frame, mask


def predict(frame):
    reference, mask = sample()
    if frame.size != reference.size or frame.tobytes() != reference.tobytes():
        raise ValueError("This demo recognizes only the sample T-shirt. Use the sample PNG and retry.")
    return Prediction(mask, "t-shirt", ("blue", "white"))
