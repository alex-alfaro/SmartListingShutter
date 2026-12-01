"""Studio inference entry points and segmentation primitives."""

from . import segmentation
from .config import provider
from .segmentation import BIREFNET_SHA256, BiRefNetBackend, Prediction, apply_mask, predict, sample, segment


def segment_png(frame, position, backend=None):
    if backend is not None:
        return segmentation.segment_png(frame, position, backend)
    if provider("BACKGROUND") == "local":
        from .local import runtime
        return runtime.segment_png(frame, position)
    from .providers.photoroom import photoroom_mask
    return segmentation.segment_png(frame, position, photoroom_mask)


def extract_metadata(images, size_options):
    selected = provider("METADATA")
    if selected == "local":
        from .local import runtime
        return runtime.extract_metadata(images, size_options)
    from .providers.metadata import extract_metadata as external_metadata
    return external_metadata(selected, images, size_options)
