import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).with_name("upload_work_item_attachment.py")
SPEC = importlib.util.spec_from_file_location("workilot_attachment_upload", SCRIPT)
upload_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(upload_module)


class AttachmentUploadTests(unittest.TestCase):
    def test_curl_config_keeps_signed_fields_out_of_arguments(self):
        credential = {
            "upload_url": "https://bucket.oss-cn-hangzhou.aliyuncs.com",
            "form_fields": {
                "key": "private/path.png",
                "policy": "signed-policy",
                "Signature": "secret-signature",
                "Content-Type": "image/png",
            },
            "content_type": "image/png",
            "size_bytes": 4,
        }
        with tempfile.TemporaryDirectory() as directory:
            image_path = Path(directory) / "screen.png"
            image_path.write_bytes(b"PNG!")
            config = upload_module.build_curl_config(
                credential["upload_url"], credential["form_fields"], image_path
            )

        self.assertIn('url = "https://bucket.oss-cn-hangzhou.aliyuncs.com"', config)
        self.assertIn('form-string = "Signature=secret-signature"', config)
        self.assertIn('form = "file=@', config)
        self.assertIn("type=image/png", config)
        self.assertIn('proto = "=https"', config)

    def test_rejects_non_https_and_url_credentials(self):
        for url in (
            "http://bucket.example.test",
            "https://token@bucket.example.test",
            "https://bucket.example.test/?signature=value",
            "https://bucket.example.test",
            "https://bucket.oss-cn-hangzhou.aliyuncs.com:8443",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                upload_module.build_curl_config(url, {"key": "value"}, Path("screen.png"))

    def test_accepts_an_explicit_custom_oss_host(self):
        with patch.dict("os.environ", {"WORKILOT_OSS_ALLOWED_HOSTS": "oss.example.test,cdn.example.test"}):
            config = upload_module.build_curl_config(
                "https://oss.example.test",
                {"key": "private/path.png"},
                Path("screen.png"),
            )
        self.assertIn('url = "https://oss.example.test"', config)

    def test_rejects_lookalike_aliyun_hostname(self):
        with self.assertRaises(ValueError):
            upload_module.build_curl_config(
                "https://aliyuncs.com.attacker.test",
                {"key": "private/path.png"},
                Path("screen.png"),
            )

    def test_image_signature_matches_supported_extensions(self):
        self.assertTrue(upload_module._has_image_signature(".png", b"\x89PNG\r\n\x1a\nrest"))
        self.assertTrue(upload_module._has_image_signature(".jpg", b"\xff\xd8\xffrest"))
        self.assertTrue(upload_module._has_image_signature(".webp", b"RIFFxxxxWEBPrest"))
        self.assertFalse(upload_module._has_image_signature(".png", b"PNG!"))

    def test_rejects_invalid_form_field_names(self):
        with self.assertRaises(ValueError):
            upload_module.build_curl_config(
                "https://bucket.example.test",
                {"bad field": "value"},
                Path("screen.png"),
            )


if __name__ == "__main__":
    unittest.main()
