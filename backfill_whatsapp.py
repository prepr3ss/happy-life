from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import message_store
import wppconnect_client
import wppconnect_webhook

BASE_DIR = Path(__file__).resolve().parent
DASHBOARD_DATA = BASE_DIR / "data" / "dashboard_data.json"


def load_prospect_phones(limit: int | None = None) -> list[str]:
    if not DASHBOARD_DATA.exists():
        raise SystemExit(f"Dashboard data not found: {DASHBOARD_DATA}. Build the dashboard first.")
    payload = json.loads(DASHBOARD_DATA.read_text(encoding="utf-8"))
    phones: list[str] = []
    seen: set[str] = set()
    for row in payload.get("rows", []):
        phone = message_store.normalize_phone(row.get("phone"))
        if not phone or phone in seen:
            continue
        seen.add(phone)
        phones.append(phone)
        if limit and len(phones) >= limit:
            break
    return phones


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill WhatsApp history from WPPConnect into the dashboard store.")
    parser.add_argument("--phone", action="append", default=None, help="Phone number to sync. Repeatable.")
    parser.add_argument("--limit", type=int, default=None, help="Maximum number of prospect phones.")
    parser.add_argument("--sleep", type=float, default=0.8, help="Delay between chats in seconds.")
    parser.add_argument("--load-older", action="store_true", help="Ask WPPConnect to load older messages first.")
    parser.add_argument("--dry-run", action="store_true", help="Read messages without storing them.")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--session", default=None)
    parser.add_argument("--secret", default=None)
    args = parser.parse_args()

    phones = [message_store.normalize_phone(phone) for phone in (args.phone or [])]
    phones = [phone for phone in phones if phone]
    if not phones:
        phones = load_prospect_phones(args.limit)

    client = wppconnect_client.WppConnectClient(
        base_url=args.base_url,
        session=args.session,
        secret=args.secret,
    )

    message_store.init_db()
    total_received = 0
    total_stored = 0

    for index, phone in enumerate(phones, start=1):
        if args.load_older:
            try:
                client.load_messages(phone)
            except Exception as exc:
                print(f"[{index}/{len(phones)}] load-older failed for {phone}: {exc}")
        try:
            raw_messages = client.all_messages(phone)
        except Exception as exc:
            print(f"[{index}/{len(phones)}] fetch failed for {phone}: {exc}")
            continue

        parsed = [
            message
            for item in raw_messages
            if (message := wppconnect_webhook.parse_message(item))
        ]
        stored = 0
        if not args.dry_run:
            for message in parsed:
                if message_store.insert_message(message):
                    stored += 1
        total_received += len(parsed)
        total_stored += stored
        print(f"[{index}/{len(phones)}] {phone}: received={len(parsed)} stored={stored}")
        if args.sleep > 0 and index < len(phones):
            time.sleep(args.sleep)

    print(f"Done. received={total_received} stored={total_stored} phones={len(phones)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())