from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import message_store
import wppconnect_client
import wppconnect_webhook


class WebhookParserTests(unittest.TestCase):
    def test_parses_inbound_message(self) -> None:
        payload = {
            "event": "onmessage",
            "data": {
                "from": "6281234567890@c.us",
                "body": "Halo, saya mau tanya premi.",
                "id": {"_serialized": "ABC123"},
                "timestamp": 1700000000,
                "fromMe": False,
                "isGroupMsg": False,
            },
        }
        messages = wppconnect_webhook.parse_webhook(payload)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["phone"], "081234567890")
        self.assertEqual(messages[0]["direction"], "inbound")
        self.assertEqual(messages[0]["body"], "Halo, saya mau tanya premi.")
        self.assertEqual(messages[0]["wa_message_id"], "ABC123")
        self.assertTrue(messages[0]["created_at"].startswith("2023-"))

    def test_parses_outbound_message(self) -> None:
        payload = {
            "event": "onmessage",
            "data": {
                "fromMe": True,
                "to": "6281234567890@c.us",
                "body": "Baik, saya bantu.",
                "id": {"_serialized": "OUT123"},
                "timestamp": 1700000000,
            },
        }
        messages = wppconnect_webhook.parse_webhook(payload)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["direction"], "outbound")
        self.assertEqual(messages[0]["phone"], "081234567890")

    def test_ignores_groups_and_non_message_events(self) -> None:
        group = {
            "event": "onmessage",
            "data": {
                "from": "123456789@g.us",
                "body": "group message",
                "isGroupMsg": True,
            },
        }
        self.assertEqual(wppconnect_webhook.parse_webhook(group), [])
        self.assertEqual(wppconnect_webhook.parse_webhook({"event": "onstatechange"}), [])

    def test_opt_out_detection(self) -> None:
        self.assertTrue(wppconnect_webhook.is_opt_out("STOP"))
        self.assertTrue(wppconnect_webhook.is_opt_out("tolong berhenti"))
        self.assertFalse(wppconnect_webhook.is_opt_out("saya tertarik"))


class WppConnectClientTests(unittest.TestCase):
    def test_chat_id_normalization(self) -> None:
        self.assertEqual(wppconnect_client.chat_id("081234567890"), "6281234567890@c.us")
        self.assertEqual(wppconnect_client.chat_id("6281234567890@c.us"), "6281234567890@c.us")

    def test_response_list_extraction(self) -> None:
        payload = {"status": True, "response": [{"body": "hello"}, "ignore"]}
        self.assertEqual(wppconnect_client.WppConnectClient._as_list(payload), [{"body": "hello"}])


class MessageStoreTests(unittest.TestCase):
    def test_insert_dedupe_and_conversations(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "crm.sqlite"
            message_store.init_db(path)
            first = {
                "dedupe_key": "wpp:1",
                "wa_message_id": "1",
                "phone": "081234567890",
                "direction": "inbound",
                "body": "Halo",
                "created_at": "2026-01-01T10:00:00+00:00",
            }
            self.assertTrue(message_store.insert_message(first, path))
            self.assertFalse(message_store.insert_message(first, path))
            second = {
                "dedupe_key": "wpp:2",
                "wa_message_id": "2",
                "phone": "6281234567890",
                "direction": "outbound",
                "body": "Halo juga",
                "created_at": "2026-01-01T10:01:00+00:00",
            }
            self.assertTrue(message_store.insert_message(second, path))
            self.assertEqual(message_store.message_count(path), 2)
            conversations = message_store.list_conversations(path=path)
            self.assertEqual(len(conversations), 1)
            self.assertEqual(conversations[0]["phone"], "081234567890")
            self.assertEqual(conversations[0]["message_count"], 2)
            messages = message_store.list_messages("6281234567890", path=path)
            self.assertEqual([item["body"] for item in messages], ["Halo", "Halo juga"])

    def test_opt_out_store(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "crm.sqlite"
            message_store.init_db(path)
            message_store.add_opt_out("081234567890", "STOP", path)
            self.assertTrue(message_store.is_opted_out("6281234567890", path))
            self.assertFalse(message_store.is_opted_out("081200000000", path))


if __name__ == "__main__":
    unittest.main()