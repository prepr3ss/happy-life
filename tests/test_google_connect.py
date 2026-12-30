from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import google_sheet_connect


class GoogleConnectTests(unittest.TestCase):
    def test_extract_sheet_id(self) -> None:
        self.assertEqual(
            google_sheet_connect.extract_sheet_id(
                "https://docs.google.com/spreadsheets/d/ABC123/edit#gid=0"
            ),
            "ABC123",
        )
        self.assertEqual(google_sheet_connect.extract_sheet_id("ABC123"), "ABC123")

    def test_service_account_email(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "service.json"
            path.write_text(json.dumps({"client_email": "bot@example.com"}), encoding="utf-8")
            self.assertEqual(google_sheet_connect.service_account_email(path), "bot@example.com")

    def test_connect_writes_config(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config_path = root / "config.google.json"
            credentials_path = root / "service.json"
            credentials_path.write_text(json.dumps({"client_email": "bot@example.com"}), encoding="utf-8")
            with mock.patch.object(google_sheet_connect, "CONFIG_PATH", config_path), \
                 mock.patch.object(google_sheet_connect, "credentials_path", return_value=credentials_path), \
                 mock.patch.object(google_sheet_connect, "list_worksheets", return_value=["Form Responses 4"]):
                result = google_sheet_connect.connect_sheet(
                    "https://docs.google.com/spreadsheets/d/ABC123/edit",
                    "Form Responses 4",
                )
            self.assertTrue(result["configured"])
            self.assertEqual(result["sheet_id"], "ABC123")
            saved = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["worksheet"], "Form Responses 4")

    def test_connect_rejects_unknown_worksheet(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            credentials_path = root / "service.json"
            credentials_path.write_text("{}", encoding="utf-8")
            with mock.patch.object(google_sheet_connect, "credentials_path", return_value=credentials_path), \
                 mock.patch.object(google_sheet_connect, "list_worksheets", return_value=["Form Responses 4"]):
                with self.assertRaises(google_sheet_connect.GoogleConnectError):
                    google_sheet_connect.connect_sheet("ABC123", "Missing")


if __name__ == "__main__":
    unittest.main()