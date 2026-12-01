"""Execute prepared requests inside the local model worker."""

import hashlib
from io import BytesIO
import json
from pathlib import Path
import time

from PIL import Image

from sls.inference.segmentation import birefnet, segment


def run_segmentation(directory, request):
    warm = birefnet.loaded
    started = time.perf_counter()
    birefnet.prepare()
    loaded = time.perf_counter()
    position = request["positions"][0]
    with Image.open(directory / f"{position}.png") as frame:
        cutout = segment(frame.copy(), position, backend=birefnet)
    inferred = time.perf_counter()
    output = BytesIO()
    cutout.save(output, format="PNG")
    png = output.getvalue()
    encoded = time.perf_counter()
    (directory / "cutout.png").write_bytes(png)
    profile = birefnet.timings
    profile.update(kind="segment", warm=warm, load_seconds=loaded-started,
                   inference_seconds=inferred-loaded, encode_seconds=encoded-inferred)
    return profile


def run_metadata(directory, request, cache, model_root):
    import torch
    from sls.metadata import suggestions
    from sls.inference.local.metadata_models import MetadataModel, MODELS
    from sls.inference.vision import PROMPT, prepare_image
    from sls.workflow import CATEGORIES
    started = time.perf_counter()
    warm = "metadata" in cache
    if not warm:
        cache["metadata"] = MetadataModel("qwen8b", model_root, request["size_options"])
    model = cache["metadata"]
    model.size_options = request["size_options"]
    model.prompt = PROMPT.replace("CATEGORY_OPTIONS", json.dumps(CATEGORIES)).replace("SIZE_OPTIONS", json.dumps(model.size_options))
    loaded = time.perf_counter()
    views = [(position, prepare_image(directory / f"{position}.png")) for position in request["positions"]]
    prepared_images = time.perf_counter()
    prediction, raw = model.predict(views)
    fields, missing = suggestions(prediction, request["size_options"])
    result = dict(fields=fields, prediction=prediction, raw=raw,
                  ocr_text=prediction.get("ocr_text", ""), missing=missing,
                  uncertainty=None, source_positions=request["positions"],
                  field_sources=dict(category=["front", "back"], colors=["front", "back"],
                                     patterns=["front", "back"], prints=["front", "back"],
                                     brand=["label"], size=["label"]),
                  configuration=dict(model=MODELS["qwen8b"][0], revision=MODELS["qwen8b"][1],
                      adapter_sha256=hashlib.sha256(Path(__file__).with_name("metadata_models.py").read_bytes()).hexdigest(),
                      prompt=model.prompt, size_options=request["size_options"], quantization="nf4-double-bfloat16",
                      max_new_tokens=384, do_sample=False),
                  timing=dict(load_seconds=loaded-started, inference_seconds=time.perf_counter()-loaded))
    (directory / "result.json").write_text(json.dumps(result), encoding="utf-8")
    profile = dict(model.timings)
    profile.update(kind="metadata", warm=warm, **result["timing"],
                   image_prepare_seconds=prepared_images-loaded,
                   peak_torch_allocated_bytes=torch.cuda.max_memory_allocated(),
                   peak_torch_reserved_bytes=torch.cuda.max_memory_reserved())
    return profile
