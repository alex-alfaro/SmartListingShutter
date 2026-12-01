from io import BytesIO
import json
import os
import unittest
from unittest.mock import patch

import httpx
from PIL import Image

from sls import inference


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.frame = Image.new("RGB", (4, 3), "red")
        environment = patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def test_local_defaults_ignore_keys_and_never_call_http(self):
        os.environ["OPENAI_API_KEY"] = "unused"
        with patch("httpx.post") as post, patch("sls.inference.local.runtime.segment_png") as segment, \
                patch("sls.inference.local.runtime.extract_metadata") as metadata:
            inference.segment_png(self.frame, "front")
            inference.extract_metadata({}, [])
            segment.assert_called_once_with(self.frame, "front")
            metadata.assert_called_once_with({}, [])
            post.assert_not_called()

    def test_external_cutout_keeps_source_pixels(self):
        os.environ.update(SLS_BACKGROUND_PROVIDER="claid", CLAID_API_KEY="fixture")
        output = Image.new("RGBA", self.frame.size, "blue")
        output.putpixel((1, 0), (0, 0, 255, 64))
        buf = BytesIO()
        output.save(buf, format="PNG")
        url = "https://dl.claid.ai/sample.png"
        reply = httpx.Response(200, json={"data": {"output": {"tmp_url": url}}})
        with patch("httpx.post", return_value=reply) as send, patch(
            "httpx.get", return_value=httpx.Response(200, content=buf.getvalue())
        ) as download:
            with Image.open(BytesIO(inference.segment_png(self.frame, "label"))) as actual:
                self.assertEqual(actual.getpixel((1, 0)), (255, 0, 0, 64))
                self.assertEqual(actual.size, self.frame.size)
            download.assert_called_once_with(url, timeout=90)
            self.assertEqual(send.call_args.args, ("https://api.claid.ai/v1/image/edit/upload",))
            self.assertEqual(send.call_args.kwargs["headers"], {"Authorization": "Bearer fixture"})
            options = json.loads(send.call_args.kwargs["files"]["data"][1])
            self.assertEqual(options["operations"]["background"], {"remove": True, "color": "transparent"})
            self.assertEqual(options["output"]["format"], "png")
            self.assertEqual(inference.provider("METADATA"), "local")

    def test_missing_key_bad_response_and_unknown_provider(self):
        os.environ["SLS_BACKGROUND_PROVIDER"] = "claid"
        with patch("httpx.post") as send, self.assertRaisesRegex(ValueError, "CLAID_API_KEY"):
            inference.segment_png(self.frame, "front")
        send.assert_not_called()
        os.environ["CLAID_API_KEY"] = "private"
        with patch("httpx.post", return_value=httpx.Response(401, text="private")):
            with self.assertRaisesRegex(ValueError, "HTTP 401") as error:
                inference.segment_png(self.frame, "front")
            self.assertNotIn("private", str(error.exception))
        os.environ["SLS_METADATA_PROVIDER"] = "invalid"
        with self.assertRaisesRegex(ValueError, "SLS_METADATA_PROVIDER"):
            inference.extract_metadata({}, [])

    def test_metadata_uses_selected_vision_api_and_existing_ocr_rules(self):
        raw = json.dumps(dict(category="top", colors=["red"], brand="unknown", size=["wrong"],
                              patterns=[], prints=[], ocr_text="92"))
        for selected in ("openai", "anthropic"):
            with self.subTest(provider=selected):
                os.environ.update(SLS_METADATA_PROVIDER=selected, SLS_METADATA_MODEL="fixture-model")
                os.environ[selected.upper() + "_API_KEY"] = "fixture"
                body = {"choices": [{"message": {"content": raw}}]} if selected == "openai" else {
                    "content": [{"type": "text", "text": raw}]}
                with patch("httpx.post", return_value=httpx.Response(200, json=body)) as send:
                    result = inference.extract_metadata({"label": self.frame}, ["92"])
                self.assertEqual(result["fields"]["size"], ["92"])
                self.assertEqual(result["configuration"], {"provider": selected, "model": "fixture-model"})
                if selected == "openai":
                    self.assertEqual(send.call_args.args[0], "https://api.openai.com/v1/chat/completions")
                    self.assertEqual(send.call_args.kwargs["headers"], {"Authorization": "Bearer fixture"})
                else:
                    self.assertEqual(send.call_args.args[0], "https://api.anthropic.com/v1/messages")
                    self.assertEqual(send.call_args.kwargs["headers"],
                                     {"x-api-key": "fixture", "anthropic-version": "2023-06-01"})
                blocks = send.call_args.kwargs["json"]["messages"][0]["content"]
                self.assertEqual(blocks[1]["text"], "label")
                self.assertEqual(blocks[2]["type"], "image_url" if selected == "openai" else "image")
                self.assertEqual(inference.provider("BACKGROUND"), "local")
