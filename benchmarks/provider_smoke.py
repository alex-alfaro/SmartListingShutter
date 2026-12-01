"""Run one real background-removal request and one real metadata request on the sample shirt."""

import argparse
from io import BytesIO
import sys

from PIL import Image

from sls import inference
from sls.inference import sample
from sls.inference.config import api_key
from sls.metadata import SIZE_OPTIONS, validate_metadata


def run():
    metadata = inference.provider("METADATA")
    if inference.provider("BACKGROUND") != "photoroom" or metadata == "local":
        raise ValueError("Set SLS_BACKGROUND_PROVIDER=photoroom and SLS_METADATA_PROVIDER=openai or anthropic.")
    # Check both credentials before spending quota on the first request.
    api_key("PHOTOROOM_API_KEY")
    api_key(f"{metadata.upper()}_API_KEY")

    frame, _ = sample()
    print("Sending the generated sample shirt to Photoroom.", flush=True)
    png = inference.segment_png(frame, "front")
    with Image.open(BytesIO(png), formats=["PNG"]) as cutout:
        if cutout.mode != "RGBA" or cutout.size != frame.size:
            raise ValueError("Expected an RGBA cutout at the original dimensions.")
        low, high = cutout.getchannel("A").getextrema()
        if low == high or cutout.convert("RGB").tobytes() != frame.tobytes():
            raise ValueError("Expected a nonuniform alpha mask and the original RGB pixels.")
        print(f"Cutout passed. Sending the prepared front view to {metadata}.", flush=True)
        result = inference.extract_metadata({"front": cutout}, SIZE_OPTIONS)
    validate_metadata(**result["fields"])
    print(f"Metadata passed ({metadata}, {result['configuration']['model']}).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True,
                        help="send the generated image to the configured providers; charges may apply")
    parser.parse_args()
    try:
        run()
    except (ValueError, OSError) as error:
        print(f"Smoke test failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
