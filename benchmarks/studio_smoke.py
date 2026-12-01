"""Run the real local models through live/replay studio callbacks in an isolated store."""

import argparse
import asyncio
import base64
from io import BytesIO
import json
from pathlib import Path
import time
from uuid import uuid4

from PIL import Image

from benchmarks.metadata_dataset import selection_root
from app import create_app
from sls.inference.config import provider
from sls.storage import ListingStorage
from sls.workflow import POSITIONS


async def run(args):
    if provider("BACKGROUND") != "local" or provider("METADATA") != "local":
        raise ValueError("The studio smoke test requires both providers to be local. "
                         "For external providers, run python -m benchmarks.provider_smoke --live.")
    args.output.mkdir(parents=True, exist_ok=False)
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    garment = next(item for item in selection["garments"] if item["id"] == args.garment)
    evidence = dict(garment=args.garment, runs=[])
    for replay in (False, True):
        storage = ListingStorage(args.output / ("replay" if replay else "live"))
        if replay:
            (storage.root / "dataset1").mkdir()
            (storage.root / "dataset1" / "smoke.mov").touch()
        app = create_app(storage, replay=replay)
        station = next(block for block in app.blocks.values() if hasattr(block, "suggest_metadata"))
        draft = dict(id=str(uuid4()), session="a4-27-smoke", photos={}, cutouts={}, receipts={},
                     folder="dataset1", name="smoke.mov", timestamps=dict.fromkeys(POSITIONS, 1))
        station.open_item(draft)
        measurements = []
        def measure(name, call):
            start = time.perf_counter()
            result = call()
            elapsed = time.perf_counter() - start
            measurements.append(dict(operation=name, seconds=elapsed))
            print(f"{'replay' if replay else 'live'} {name} {elapsed:.2f}s", flush=True)
            return result
        for position in POSITIONS:
            with Image.open(selection_root(args.selection) / garment["views"][position]["source"]) as source:
                output = BytesIO()
                source.convert("RGB").save(output, format="PNG")
            draft["photos"][position] = "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()
            shot = measure(position, lambda: station.process_shot(dict(draft, position=position, photo=draft["photos"][position])))
            draft["cutouts"][position], draft["receipts"][position] = shot["cutout"], shot["receipt"]
        result = measure("metadata", lambda: station.suggest_metadata(draft))
        if not replay:
            shot = measure("retake-front", lambda: station.process_shot(dict(draft, position="front", photo=draft["photos"]["front"])))
            draft["cutouts"]["front"], draft["receipts"]["front"] = shot["cutout"], shot["receipt"]
            result = measure("metadata-after-retake", lambda: station.suggest_metadata(draft))
            result = measure("metadata-retry", lambda: station.suggest_metadata(draft))
        # Reviewed dataset values exercise correction persistence without treating predictions as ground truth.
        draft.update(garment["annotations"])
        draft.update(suggestion=result["suggestion"], metadata_receipt=result["receipt"])
        station.confirm_item(draft)
        station.confirm_item(draft)
        rows = ListingStorage(storage.root).list_session(draft["session"])
        assert len(rows) == 1
        for field, value in garment["annotations"].items():
            assert rows[0][field] == value, field
        assert rows[0]["suggestions"] == result["suggestion"]
        gallery = station.open_item(dict(draft, id=str(uuid4())))["gallery"]
        assert gallery[0]["size"] == draft["size"]
        assert gallery[0]["prints"] == draft["prints"]
        if replay:
            assert not storage.pending_exports()
        evidence["runs"].append(dict(replay=replay, measurements=measurements,
                                     suggestion=result["suggestion"], corrections=rows[0]["corrections"]))
        (args.output / "evidence.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        app.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, default=Path(__file__).with_name("manifests") / "metadata_dataset_selection.json")
    parser.add_argument("--garment", default="local-PXL_20261110_085531498")
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(run(parser.parse_args()))
