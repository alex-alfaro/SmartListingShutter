"""Local Windows mask adapters. Download assets separately before inference."""
import hashlib
import time

import numpy as np
from PIL import Image

from .checkpoints import ROOT, verify_snapshot

PROMPT = "clothing. shirt. trousers. shorts. dress. skirt. jacket. sweater. bodysuit. garment fabric."


def normalize(image, size):
    pixels = np.asarray(image.resize((size, size), Image.Resampling.LANCZOS), dtype=np.float32)
    pixels /= max(float(pixels.max()), 1e-6)
    pixels = (pixels - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array(
        [0.229, 0.224, 0.225], dtype=np.float32)
    return pixels.transpose(2, 0, 1)[None].copy()


def probability_mask(prediction, size):
    prediction = np.asarray(prediction).squeeze()
    if prediction.ndim != 2 or not np.isfinite(prediction).all():
        raise ValueError("Model returned an invalid probability map.")
    low, high = float(prediction.min()), float(prediction.max())
    if high <= low:
        raise ValueError("Model returned a constant probability map.")
    pixels = ((prediction - low) / (high - low) * 255).clip(0, 255).astype(np.uint8)
    return Image.fromarray(pixels).resize(size, Image.Resampling.LANCZOS)


class OnnxMask:
    def __init__(self, name, size, checksum):
        self.name = name
        self.size = size
        self.checksum = checksum
        self.session = None
        self.metadata = {}

    def prepare(self, *, cpu=False, checkpoint=None):
        if not cpu:
            import torch  # Load matching CUDA/cuDNN DLLs before ONNX Runtime on Windows.
        import onnxruntime as ort

        path = checkpoint or ROOT / f"{self.name}.onnx"
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "md5").hexdigest()
        if digest != self.checksum:
            raise ValueError(f"Unexpected checkpoint checksum for {self.name}.")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        self.session = ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"] if cpu else [
            ("CUDAExecutionProvider", {"cudnn_conv_algo_search": "HEURISTIC"}), "CPUExecutionProvider",
        ])
        if not cpu and "CUDAExecutionProvider" not in self.session.get_providers():
            raise RuntimeError("CUDA provider unavailable; GPU comparison requires GPU execution.")
        with path.open("rb") as stream:
            sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
        self.metadata = dict(checkpoint=self.name, sha256=sha256, input_size=self.size,
                             providers=self.session.get_providers(), precision="float32")

    def __call__(self, image, position):
        started = time.perf_counter()
        pixels = normalize(image, self.size)
        prepared = time.perf_counter()
        output = self.session.run(None, {self.session.get_inputs()[0].name: pixels})[0]
        inferred = time.perf_counter()
        prediction = output[:, 0]
        if self.name == "birefnet-general":
            prediction = 1 / (1 + np.exp(-np.clip(prediction, -80, 80)))
        mask = probability_mask(prediction, image.size)
        self.timings = dict(preprocess_seconds=prepared-started, gpu_seconds=inferred-prepared,
                            postprocess_seconds=time.perf_counter()-inferred)
        return mask


class GroundedMask:
    def __init__(self):
        self.metadata = {}

    def prepare(self):
        import torch
        from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection, Sam2Model, Sam2Processor

        if not torch.cuda.is_available():
            raise RuntimeError("CUDA is required for this comparison.")
        torch.set_num_threads(4)
        detector_lock = verify_snapshot("grounding-dino-tiny")
        segmenter_lock = verify_snapshot("sam2.1-hiera-small")
        self.detector_processor = AutoProcessor.from_pretrained(ROOT / "grounding-dino-tiny", local_files_only=True)
        self.detector = AutoModelForZeroShotObjectDetection.from_pretrained(
            ROOT / "grounding-dino-tiny", local_files_only=True,
            disable_custom_kernels=True).eval().to("cuda")
        self.segmenter_processor = Sam2Processor.from_pretrained(ROOT / "sam2.1-hiera-small", local_files_only=True)
        self.segmenter = Sam2Model.from_pretrained(
            ROOT / "sam2.1-hiera-small", local_files_only=True).eval().to("cuda")
        self.metadata = dict(detector=detector_lock, segmenter=segmenter_lock,
                             prompt=PROMPT, box_threshold=0.25, text_threshold=0.25,
                             detection_order="descending score, original query order for ties",
                             precision="float32", multimask_output=False, disable_custom_kernels=True)

    def __call__(self, image, position):
        import torch

        inputs = self.detector_processor(images=image, text=PROMPT, return_tensors="pt").to("cuda")
        with torch.inference_mode():
            outputs = self.detector(**inputs)
        detections = self.detector_processor.post_process_grounded_object_detection(
            outputs, inputs.input_ids, threshold=0.25, text_threshold=0.25,
            target_sizes=[(image.height, image.width)],
        )[0]
        if not len(detections["boxes"]):
            raise ValueError("No qualifying garment detection.")
        chosen = int(torch.argmax(detections["scores"]).item())
        box = detections["boxes"][chosen].detach().cpu().tolist()
        inputs = self.segmenter_processor(images=image, input_boxes=[[box]], return_tensors="pt").to("cuda")
        with torch.inference_mode():
            outputs = self.segmenter(**inputs, multimask_output=False)
        masks = self.segmenter_processor.post_process_masks(outputs.pred_masks.cpu(), inputs["original_sizes"])[0]
        return Image.fromarray(masks[0, 0].numpy().astype(np.uint8) * 255)


def create_birefnet():
    """Create an independent instance of the owner-approved mask adapter."""
    return OnnxMask("birefnet-general", 1024, "7a35a0141cbbc80de11d9c9a28f52697")


u2net = OnnxMask("u2net", 320, "60024c5c889badc19c04ad937298a77b")
birefnet = create_birefnet()
grounded_sam2 = GroundedMask()
