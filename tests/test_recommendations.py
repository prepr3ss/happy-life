from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import message_store
import recommendations


class RecommendationTests(unittest.TestCase):
    def test_builds_ranked_candidates_and_skips_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dashboard_path = root / "dashboard_data.json"
            followups_path = root / "followups.json"
            db_path = root / "crm.sqlite"
            now = datetime.now(timezone.utc).isoformat()
            dashboard = {
                "rows": [
                    {
                        "key": "hot-1",
                        "name": "Sari",
                        "phone": "081234567890",
                        "default_status": "Hot",
                        "product": "Health",
                        "budget_total": 1_500_000,
                        "response_date": now[:10],
                    },
                    {
                        "key": "warm-1",
                        "name": "Budi",
                        "phone": "081200000001",
                        "default_status": "Warm",
                        "product": "Life",
                        "budget_total": 600_000,
                        "response_date": "2026-01-01",
                    },
                    {
                        "key": "closed-1",
                        "name": "Closed",
                        "phone": "081200000002",
                        "default_status": "Hot",
                        "product": "Health",
                        "budget_total": 2_000_000,
                        "response_date": now[:10],
                    },
                    {
                        "key": "contacted-1",
                        "name": "Contacted",
                        "phone": "081200000003",
                        "default_status": "Hot",
                        "product": "Health",
                        "budget_total": 2_000_000,
                        "response_date": now[:10],
                    },
                ]
            }
            dashboard_path.write_text(json.dumps(dashboard), encoding="utf-8")
            followups_path.write_text(
                json.dumps(
                    {
                        "closed-1": {"status": "not_interested", "note": "", "updated_at": now},
                        "contacted-1": {"status": "contacted", "note": "", "updated_at": now},
                    }
                ),
                encoding="utf-8",
            )
            message_store.init_db(db_path)
            message_store.insert_message(
                {
                    "dedupe_key": "wpp:hot-1",
                    "wa_message_id": "hot-1",
                    "phone": "081234567890",
                    "direction": "inbound",
                    "body": "Bisa kirim rincian manfaatnya?",
                    "created_at": now,
                },
                db_path,
            )

            result = recommendations.build_recommendations(
                dashboard_path=dashboard_path,
                db_path=db_path,
                followups_path=followups_path,
                limit=10,
                use_llm=False,
            )
            self.assertEqual(result["count"], 2)
            keys = [item["prospect_key"] for item in result["items"]]
            self.assertEqual(keys, ["hot-1", "warm-1"])
            self.assertTrue(result["items"][0]["awaiting_reply"])
            self.assertIn("Sari", result["items"][0]["message"])
            self.assertIn("belum dibalas", result["items"][0]["reason"])

    def test_budget_band(self) -> None:
        self.assertEqual(recommendations.budget_band(1_500_000), "Rp 1–2 juta")
        self.assertEqual(recommendations.budget_band(500_000), "Rp 500 ribu–1 juta")


if __name__ == "__main__":
    unittest.main()