"""Private Space entry point. Register the accelerator before importing torch."""
import spaces
import json
from pathlib import Path

import torch
from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

from sls.inference.local.benchmark_models import create_birefnet
from sls.inference.local.metadata_models import MODELS
from sls.inference.segmentation import BIREFNET_SHA256, segment_png
from sls.inference.vision import PROMPT, parse_json, prepare_cutout
from sls.metadata import suggestions
from sls.storage import ListingStorage
from sls.studio import create_app
from sls.workflow import CATEGORIES


def load_segmenter():
    path = Path(torch.hub.get_dir()) / "checkpoints" / "BiRefNet-general-epoch_244.onnx"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        url = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/" + path.name
        torch.hub.download_url_to_file(url, str(path), hash_prefix=BIREFNET_SHA256)
    backend = create_birefnet()
    backend.prepare(cpu=True, checkpoint=path)
    if backend.metadata["sha256"] != BIREFNET_SHA256:
        raise ValueError("Unexpected BiRefNet checkpoint.")
    return backend


segmenter = load_segmenter()
name, revision = MODELS["qwen8b"]
repo = f"Qwen/{name}"
processor = AutoProcessor.from_pretrained(repo, revision=revision)
model = Qwen3VLForConditionalGeneration.from_pretrained(
    repo, revision=revision, dtype=torch.bfloat16
).eval().to("cuda")


@spaces.GPU(duration=120)
@torch.inference_mode()
def extract_metadata(images, sizes):
    prompt = PROMPT.replace("CATEGORY_OPTIONS", json.dumps(CATEGORIES)).replace("SIZE_OPTIONS", json.dumps(sizes))
    content = [{"type": "text", "text": prompt}]
    for position, image in images.items():
        content.extend([{"type": "text", "text": position}, {"type": "image", "image": prepare_cutout(image)}])
    inputs = processor.apply_chat_template(
        [{"role": "user", "content": content}], tokenize=True, add_generation_prompt=True,
        return_dict=True, return_tensors="pt"
    ).to("cuda")
    output = model.generate(**inputs, max_new_tokens=384, do_sample=False)
    raw = processor.batch_decode(output[:, inputs.input_ids.shape[1]:], skip_special_tokens=True)[0]
    prediction = parse_json(raw)
    fields, missing = suggestions(prediction, sizes)
    return dict(fields=fields, missing=missing, prediction=prediction, raw=raw,
                ocr_text=prediction.get("ocr_text", ""), source_positions=list(images),
                configuration=dict(model=repo, revision=revision, precision="bfloat16"))


def segment_image(frame, position):
    return segment_png(frame, position, backend=segmenter)


if __name__ == "__main__":
    storage = ListingStorage()
    app = create_app(storage, segment_image=segment_image, infer_metadata=extract_metadata)
    app.launch(server_name="0.0.0.0", server_port=7860, share=False,
               allowed_paths=[str(storage.images), str(storage.root / "draft-previews")])
