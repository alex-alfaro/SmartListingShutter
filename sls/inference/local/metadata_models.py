"""Local, pixels-only adapters for the pinned metadata comparison."""

import json
import time

from sls.inference.vision import PROMPT, parse_json

from sls.workflow import CATEGORIES


MODELS = {
    "qwen4b": ("Qwen3-VL-4B-Instruct", "ebb281ec70b05090aa6165b016eac8ec08e71b17"),
    "qwen8b": ("Qwen3-VL-8B-Instruct", "0c351dd01ed87e9c1b53cbc748cba10e6187ff3b"),
    "florence": ("fashion-florence", "3d4728c18cfe0a84d9930d851e1ad3577466700d"),
}
FLORENCE_PROMPT = "Analyze this clothing item image and return structured fashion tags as JSON."


class MetadataModel:
    def __init__(self, candidate, root, size_options):
        import torch
        from transformers import AutoProcessor, BitsAndBytesConfig, Qwen3VLForConditionalGeneration

        self.torch = torch
        self.candidate = candidate
        self.size_options = size_options
        directory, revision = MODELS[candidate]
        path = root / directory
        if json.loads((path / "revision.json").read_text())["revision"] != revision:
            raise ValueError("Unexpected model revision")
        self.prompt = PROMPT.replace("CATEGORY_OPTIONS", json.dumps(CATEGORIES)).replace(
            "SIZE_OPTIONS", json.dumps(size_options))
        if candidate == "florence":
            from sls.inference.local.metadata_florence import load_florence
            self.model, self.processor = load_florence(path)
        else:
            options = dict(dtype=torch.bfloat16, device_map={"": "cuda:0"}, local_files_only=True)
            if candidate == "qwen8b":
                options["quantization_config"] = BitsAndBytesConfig(
                    load_in_4bit=True, bnb_4bit_quant_type="nf4",
                    bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True)
            self.model = Qwen3VLForConditionalGeneration.from_pretrained(path, **options)
            self.processor = AutoProcessor.from_pretrained(path, local_files_only=True)
        self.model.eval()

    def florence_generate(self, image, prompt):
        inputs = self.processor(text=prompt, images=image, return_tensors="pt").to("cuda")
        inputs["pixel_values"] = inputs["pixel_values"].to(self.torch.float16)
        output = self.model.generate(**inputs, max_new_tokens=256, num_beams=3, do_sample=False)
        return self.processor.batch_decode(output, skip_special_tokens=True)[0]

    def predict(self, views):
        with self.torch.inference_mode():
            if self.candidate == "florence":
                return self.predict_florence(views)
            content = [{"type": "text", "text": self.prompt}]
            for position, image in views:
                content.extend([{"type": "text", "text": position}, {"type": "image", "image": image}])
            started = time.perf_counter()
            inputs = self.processor.apply_chat_template(
                [{"role": "user", "content": content}], tokenize=True,
                add_generation_prompt=True, return_dict=True, return_tensors="pt").to("cuda")
            self.torch.cuda.synchronize()
            prepared = time.perf_counter()
            output = self.model.generate(**inputs, max_new_tokens=384, do_sample=False)
            self.torch.cuda.synchronize()
            generated = time.perf_counter()
            raw = self.processor.batch_decode(output[:, inputs.input_ids.shape[1]:], skip_special_tokens=True)[0]
            prediction = parse_json(raw)
            self.timings = dict(preprocess_seconds=prepared-started, gpu_seconds=generated-prepared,
                                decode_seconds=time.perf_counter()-generated,
                                generated_tokens=int(output.shape[1] - inputs.input_ids.shape[1]))
            return prediction, raw

    def predict_florence(self, views):
        # This fine-tune has a narrower fashion schema. Preserve unsupported fields.
        raw = []
        tags = None
        ocr = []
        for position, image in views:
            prompt = "<OCR>" if position.startswith("label") else FLORENCE_PROMPT
            text = self.florence_generate(image, prompt)
            raw.append({"position": position, "text": text})
            if position.startswith("label"):
                ocr.append(text)
            elif tags is None:
                tags = parse_json(text)
        tags = tags or {}
        text = "; ".join(ocr)
        # Exact boundary matching avoids treating 92 as a match inside 192.
        import re
        sizes = [size for size in self.size_options if re.search(
            r"(?<![\w/])" + re.escape(size) + r"(?![\w/])", text, re.IGNORECASE)]
        color = tags.get("primary_color")
        prediction = dict(category=tags.get("category"), colors=[color] if isinstance(color, str) else None,
                          brand=None, size=sizes or ["unknown"], patterns=None, prints=None, ocr_text=text)
        return prediction, raw
