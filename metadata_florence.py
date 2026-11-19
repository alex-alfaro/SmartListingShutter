"""Load the original Florence checkpoint with native Transformers classes.

Weight layout follows Hugging Face's Florence-2 conversion procedure:
https://github.com/huggingface/transformers/blob/main/src/transformers/models/florence2/convert_florence2_original_pytorch_to_hf.py
Original downloaded assets remain unchanged. Strict loading rejects missing weights.
"""

import json


def load_florence(path):
    import torch
    from safetensors.torch import load_file
    from transformers import (AddedToken, BartTokenizerFast, CLIPImageProcessor, Florence2Config,
                              Florence2ForConditionalGeneration, Florence2Processor)

    original = json.loads((path / "config.json").read_text())
    vision = original["vision_config"]
    vision.update(embed_dim=vision["dim_embed"],
                  max_temporal_embeddings=vision["visual_temporal_embedding"]["max_temporal_embeddings"],
                  max_pos_embeddings=vision["image_pos_embed"]["max_pos_embeddings"])
    original["text_config"]["model_type"] = "bart"
    tokenizer = BartTokenizerFast.from_pretrained(path, local_files_only=True)
    tokenizer.image_token = "<image>"
    tokenizer.add_tokens(AddedToken("<image>", special=True, normalized=False), special_tokens=True)
    tokenizer.image_token_id = tokenizer.convert_tokens_to_ids("<image>")
    config = Florence2Config(text_config=original["text_config"], vision_config=vision,
                             image_token_id=tokenizer.image_token_id)
    weights = load_file(path / "model.safetensors")
    converted = {}
    projector = {
        "image_projection": "image_projection.weight",
        "image_proj_norm.weight": "image_proj_norm.weight",
        "image_proj_norm.bias": "image_proj_norm.bias",
        "image_pos_embed.row_embeddings.weight": "image_position_embed.row_embeddings.weight",
        "image_pos_embed.column_embeddings.weight": "image_position_embed.column_embeddings.weight",
        "visual_temporal_embed.pos_idx_to_embed": "visual_temporal_embed.pos_idx_to_embed",
    }
    for name, value in weights.items():
        if name == "language_model.final_logits_bias":
            if torch.count_nonzero(value):
                raise ValueError("Native Florence cannot discard a nonzero logits bias")
            continue
        if name in projector:
            target = "model.multi_modal_projector." + projector[name]
            if name == "image_projection":
                value = value.T.contiguous()
        elif name.startswith("vision_tower."):
            target = "model." + name
            if ".convs." in target:
                target = target.replace(".proj.", ".conv.")
            target = target.replace(".conv1.fn.dw.", ".conv1.").replace(".conv2.fn.dw.", ".conv2.")
            for attention in ("window_attn", "channel_attn"):
                target = target.replace(f".{attention}.norm.", ".norm1.")
                target = target.replace(f".{attention}.fn.", f".{attention}.")
            target = target.replace(".ffn.norm.", ".norm2.").replace(".ffn.fn.net.", ".ffn.")
        elif name.startswith("language_model.model."):
            target = name.replace("language_model.model.", "model.language_model.")
        elif name == "language_model.lm_head.weight":
            target = "lm_head.weight"
        else:
            raise ValueError(f"Unrecognized Florence checkpoint tensor {name}")
        converted[target] = value.to(torch.float16)
    shared = converted["model.language_model.shared.weight"]
    for name in ("lm_head.weight", "model.language_model.encoder.embed_tokens.weight",
                 "model.language_model.decoder.embed_tokens.weight"):
        converted.setdefault(name, shared)
    with torch.device("meta"):
        model = Florence2ForConditionalGeneration(config)
    model.load_state_dict(converted, strict=True, assign=True)
    model.tie_weights()
    model.resize_token_embeddings(len(tokenizer), pad_to_multiple_of=64)
    processor = Florence2Processor(
        image_processor=CLIPImageProcessor.from_pretrained(path, local_files_only=True), tokenizer=tokenizer)
    return model.to("cuda"), processor
