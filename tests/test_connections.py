from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import inferhub_connect
import whatsapp_connection


class WhatsAppConnectionTests(unittest.TestCase):
    class FakeClient:
        session_name = "allianz"

        def __init__(self, payload: dict) -> None:
            self.payload = payload

        def session_state(self) -> dict:
            return self.payload

    def test_connected_status(self) -> None:
        fake = self.FakeClient({"status": "CONNECTED", "qrcode": None})
        with mock.patch.object(whatsapp_connection, "WppConnectClient", return_value=fake):
            result = whatsapp_connection.status()
        self.assertTrue(result["connected"])
        self.assertEqual(result["state"], "CONNECTED")

    def test_qr_status(self) -> None:
        fake = self.FakeClient({"status": "QRCODE", "qrcode": "data:image/png;base64,abc"})
        with mock.patch.object(whatsapp_connection, "WppConnectClient", return_value=fake):
            result = whatsapp_connection.status()
        self.assertFalse(result["connected"])
        self.assertEqual(result["qrcode"], "data:image/png;base64,abc")

    def test_unreachable_status(self) -> None:
        class Broken:
            session_name = "allianz"

            def session_state(self) -> dict:
                raise RuntimeError("not running")

        with mock.patch.object(whatsapp_connection, "WppConnectClient", return_value=Broken()):
            result = whatsapp_connection.status()
        self.assertFalse(result["running"])
        self.assertEqual(result["state"], "UNREACHABLE")


class InferHubConnectionTests(unittest.TestCase):
    def test_mask_key(self) -> None:
        self.assertEqual(inferhub_connect.mask_key("abcdefgh1234"), "••••1234")

    def test_save_tests_and_writes_config(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            config_path = Path(temporary) / "inferhub.json"
            with mock.patch.object(inferhub_connect, "CONFIG_PATH", config_path), \
                 mock.patch.object(inferhub_connect, "InferHubClient") as client_class, \
                 mock.patch.object(inferhub_connect, "status", return_value={"configured": True}):
                client_class.return_value.test.return_value = True
                result = inferhub_connect.save(
                    "test-key-1234",
                    "https://api.inferhub.dev/v1",
                    "alicn/deepseek-v4.1-flash-1017",
                )
            self.assertTrue(result["configured"])
            saved = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["api_key"], "test-key-1234")
            self.assertEqual(saved["model"], "alicn/deepseek-v4.1-flash-1017")


if __name__ == "__main__":
    unittest.main()