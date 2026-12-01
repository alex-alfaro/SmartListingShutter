import unittest
from unittest.mock import patch

from deploy.zerogpu import publish


class SpacePublishTests(unittest.TestCase):
    @patch.object(publish, "stage")
    @patch.object(publish, "HfApi")
    def test_existing_public_space_receives_no_upload(self, api_class, stage):
        api = api_class.return_value
        api.whoami.return_value = {"name": "personal"}
        api.space_info.return_value.private = False
        with self.assertRaisesRegex(RuntimeError, "public"):
            publish.main()
        api.upload_folder.assert_not_called()
        api.request_space_hardware.assert_not_called()

    @patch.object(publish, "stage")
    @patch.object(publish, "HfApi")
    def test_personal_private_zerogpu_target(self, api_class, stage):
        api = api_class.return_value
        api.whoami.return_value = {"name": "personal"}
        api.space_info.return_value.private = True
        publish.main()
        api.create_repo.assert_called_once_with(
            "personal/SmartListingShutter", repo_type="space", space_sdk="gradio",
            space_hardware="zero-a10g", private=True, exist_ok=True)
        self.assertEqual(api.upload_folder.call_args.kwargs["repo_id"], "personal/SmartListingShutter")
