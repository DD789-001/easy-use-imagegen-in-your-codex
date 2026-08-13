import argparse
import base64
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "easy_imagegen", PROJECT_ROOT / "scripts" / "easy_imagegen.py"
)
easy_imagegen = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(easy_imagegen)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"mock-image-content"


class MockAPIHandler(BaseHTTPRequestHandler):
    requests = []

    def do_GET(self):
        self.__class__.requests.append(("GET", self.path, None))
        if self.path == "/v1/models":
            self.send_json(
                {
                    "data": [
                        {"id": "text-model"},
                        {"id": "provider-image-v1"},
                    ]
                }
            )
            return
        if self.path == "/generated.png":
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.end_headers()
            self.wfile.write(PNG_BYTES)
            return
        self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length))
        self.__class__.requests.append(("POST", self.path, payload))
        if self.path == "/v1/images/generations":
            self.send_json(
                {
                    "data": [
                        {
                            "b64_json": base64.b64encode(PNG_BYTES).decode("ascii"),
                            "revised_prompt": "Revised test prompt",
                        }
                    ]
                }
            )
            return
        self.send_error(404)

    def send_json(self, payload):
        content = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format, *args):
        return


@contextmanager
def mock_api():
    MockAPIHandler.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), MockAPIHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1"
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()


class APIClientTests(unittest.TestCase):
    def test_model_probe_and_generation(self):
        with mock_api() as base_url, tempfile.TemporaryDirectory() as temp_dir:
            environment = {
                "OPENAI_BASE_URL": base_url,
                "OPENAI_API_KEY": "test-secret",
            }
            with patch.dict(os.environ, environment, clear=False):
                models, candidates = easy_imagegen.probe_models()
                output = Path(temp_dir) / "rabbit.png"
                result = easy_imagegen.generate_image(
                    "A white rabbit",
                    output,
                    "auto",
                    "1024x1024",
                    None,
                    10,
                )
                generated_content = output.read_bytes()

        self.assertEqual(models, ["text-model", "provider-image-v1"])
        self.assertEqual(candidates, ["provider-image-v1"])
        self.assertEqual(generated_content, PNG_BYTES)
        self.assertEqual(result["model"], "provider-image-v1")
        post = next(item for item in MockAPIHandler.requests if item[0] == "POST")
        self.assertEqual(post[1], "/v1/images/generations")
        self.assertEqual(post[2]["prompt"], "A white rabbit")
        self.assertNotIn("quality", post[2])

    def test_environment_validation_does_not_accept_relative_url(self):
        environment = {
            "OPENAI_BASE_URL": "provider/v1",
            "OPENAI_API_KEY": "test-secret",
        }
        with patch.dict(os.environ, environment, clear=True):
            with self.assertRaisesRegex(easy_imagegen.EasyImageGenError, "absolute HTTP"):
                easy_imagegen.env_config()

    def test_data_url_decoding(self):
        encoded = base64.b64encode(PNG_BYTES).decode("ascii")
        self.assertEqual(
            easy_imagegen.decode_data_url(f"data:image/png;base64,{encoded}"), PNG_BYTES
        )


class CodexConfigurationTests(unittest.TestCase):
    def test_configure_codex_is_idempotent_and_creates_backup(self):
        initial = "model = \"test-model\"\n\n[features]\nmemories = true\n"
        with tempfile.TemporaryDirectory() as temp_dir:
            config = Path(temp_dir) / "config.toml"
            config.write_text(initial, encoding="utf-8")
            with patch.dict(os.environ, {"CODEX_HOME": temp_dir}, clear=False):
                first = easy_imagegen.configure_codex(config)
                second = easy_imagegen.configure_codex(config)
            updated = config.read_text(encoding="utf-8")

        self.assertTrue(first["changed"])
        self.assertIsNotNone(first["backup"])
        self.assertFalse(second["changed"])
        self.assertEqual(updated.count("image_generation = false"), 1)
        self.assertEqual(updated.count("[[skills.config]]"), 1)
        self.assertIn("skills/.system/imagegen", updated)
        self.assertIn("enabled = false", updated)

    def test_existing_system_skill_entry_is_updated(self):
        initial = (
            "[[skills.config]]\n"
            'path = "/tmp/.codex/skills/.system/imagegen"\n'
            "enabled = true\n\n"
            "[features]\n"
            "image_generation = true\n"
        )
        updated = easy_imagegen.disable_system_skill(
            easy_imagegen.set_feature_disabled(initial),
            Path("/tmp/.codex/skills/.system/imagegen"),
        )
        self.assertEqual(updated.count("[[skills.config]]"), 1)
        self.assertIn("image_generation = false", updated)
        self.assertNotIn("enabled = true", updated)

    def test_dry_run_does_not_change_config(self):
        initial = "[features]\nimage_generation = true\n"
        with tempfile.TemporaryDirectory() as temp_dir:
            config = Path(temp_dir) / "config.toml"
            config.write_text(initial, encoding="utf-8")
            with patch.dict(os.environ, {"CODEX_HOME": temp_dir}, clear=False):
                result = easy_imagegen.configure_codex(config, dry_run=True)
            unchanged = config.read_text(encoding="utf-8")

        self.assertTrue(result["changed"])
        self.assertTrue(result["dry_run"])
        self.assertEqual(unchanged, initial)


class VerificationTests(unittest.TestCase):
    def test_verification_record_reuses_successful_model(self):
        with mock_api() as base_url, tempfile.TemporaryDirectory() as temp_dir:
            environment = {
                "CODEX_HOME": temp_dir,
                "OPENAI_BASE_URL": base_url,
                "OPENAI_API_KEY": "test-secret",
            }
            with patch.dict(os.environ, environment, clear=False):
                record = easy_imagegen.save_verification(base_url, "verified-image-model")
                selected = easy_imagegen.choose_model("auto", 10)
                record_text = record.read_text(encoding="utf-8")
                saved = json.loads(record_text)

        self.assertEqual(selected, "verified-image-model")
        self.assertEqual(saved["model"], "verified-image-model")
        self.assertNotIn(base_url, record_text)
        self.assertNotIn("test-secret", record_text)

    def test_disable_host_requires_matching_verification(self):
        with mock_api() as base_url, tempfile.TemporaryDirectory() as temp_dir:
            config = Path(temp_dir) / "config.toml"
            config.write_text("[features]\nimage_generation = true\n", encoding="utf-8")
            environment = {
                "CODEX_HOME": temp_dir,
                "OPENAI_BASE_URL": base_url,
                "OPENAI_API_KEY": "test-secret",
            }
            args = argparse.Namespace(config=config, dry_run=False)
            with patch.dict(os.environ, environment, clear=False):
                with self.assertRaisesRegex(
                    easy_imagegen.EasyImageGenError, "run verify first"
                ):
                    easy_imagegen.command_disable_host(args)
                self.assertIn(
                    "image_generation = true", config.read_text(encoding="utf-8")
                )

                easy_imagegen.save_verification(base_url, "provider-image-v1")
                with patch.object(easy_imagegen, "verify_feature", return_value=None):
                    exit_code = easy_imagegen.command_disable_host(args)

            self.assertEqual(exit_code, 0)
            self.assertIn(
                "image_generation = false", config.read_text(encoding="utf-8")
            )


class OnboardingTests(unittest.TestCase):
    @staticmethod
    def onboarding_args(output):
        return argparse.Namespace(
            out=output,
            size="1024x1024",
            quality=None,
            timeout=10,
        )

    def test_default_answers_send_no_image_request_and_change_no_config(self):
        with mock_api() as base_url, tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "verification.png"
            config = Path(temp_dir) / "config.toml"
            config.write_text("[features]\nimage_generation = true\n", encoding="utf-8")
            environment = {
                "CODEX_HOME": temp_dir,
                "OPENAI_BASE_URL": base_url,
                "OPENAI_API_KEY": "test-secret",
            }
            with patch.dict(os.environ, environment, clear=False), patch(
                "builtins.input", side_effect=["", ""]
            ):
                exit_code = easy_imagegen.command_onboard(self.onboarding_args(output))

            post_requests = [item for item in MockAPIHandler.requests if item[0] == "POST"]
            self.assertEqual(exit_code, 0)
            self.assertEqual(post_requests, [])
            self.assertFalse(output.exists())
            self.assertIn("image_generation = true", config.read_text(encoding="utf-8"))

    def test_successful_verification_leaves_host_tools_unchanged_by_default(self):
        with mock_api() as base_url, tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "verification.png"
            config = Path(temp_dir) / "config.toml"
            config.write_text("[features]\nimage_generation = true\n", encoding="utf-8")
            environment = {
                "CODEX_HOME": temp_dir,
                "OPENAI_BASE_URL": base_url,
                "OPENAI_API_KEY": "test-secret",
            }
            with patch.dict(os.environ, environment, clear=False), patch(
                "builtins.input", side_effect=["", "y", ""]
            ):
                exit_code = easy_imagegen.command_onboard(self.onboarding_args(output))
                record_exists = easy_imagegen.verification_path().exists()

            self.assertEqual(exit_code, 0)
            self.assertTrue(output.exists())
            self.assertTrue(record_exists)
            self.assertIn("image_generation = true", config.read_text(encoding="utf-8"))

    def test_explicit_confirmation_disables_host_tools(self):
        with mock_api() as base_url, tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "verification.png"
            config = Path(temp_dir) / "config.toml"
            config.write_text("[features]\nimage_generation = true\n", encoding="utf-8")
            environment = {
                "CODEX_HOME": temp_dir,
                "OPENAI_BASE_URL": base_url,
                "OPENAI_API_KEY": "test-secret",
            }
            with patch.dict(os.environ, environment, clear=False), patch(
                "builtins.input", side_effect=["", "y", "y"]
            ), patch.object(easy_imagegen, "verify_feature", return_value=None):
                exit_code = easy_imagegen.command_onboard(self.onboarding_args(output))

            self.assertEqual(exit_code, 0)
            updated = config.read_text(encoding="utf-8")
            self.assertIn("image_generation = false", updated)
            self.assertIn("skills/.system/imagegen", updated)


if __name__ == "__main__":
    unittest.main()
