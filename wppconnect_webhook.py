from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from message_store import normalize_phone

OPT_OUT_PHRASES = {
    "stop",
    "berhenti",
    "jangan hubungi",
    "jangan chat",
    "unsubscribe",
    "remove",
}


def is_opt_out(body: str) -> bool:
    text = (body or "").strip().lower()
    return any(phrase in text for phrase in OPT_OUT_PHRASES)


def _message_id(data: dict[str, Any]) -> str:
    value = data.get("id")
    if isinstance(value, dict):
        return str(value.get("_serialized") or value.get("id") or "")
    return str(value or "")


def _timestamp(data: dict[str, Any]) -> str:
    value = data.get("timestamp") or data.get("t")
    if value is None:
        return datetime.now(timezone.utc).isoformat()
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number > 10_000_000_000:
        number = number / 1000
    return datetime.fromtimestamp(number, tz=timezone.utc).isoformat()


def _body(data: dict[str, Any]) -> str:
    for key in ("body", "caption", "content", "text"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return "[media]"


def parse_message(item: dict[str, Any]) -> dict[str, Any] | None:
    data = item.get("message") if isinstance(item.get("message"), dict) else item
    from_me = bool(data.get("fromMe") or data.get("from_me"))
    chat_id = str(
        data.get("chatId")
        or (data.get("to") if from_me else data.get("from"))
        or data.get("from")
        or ""
    )
    if not chat_id or chat_id.endswith("@g.us") or data.get("isGroupMsg") or data.get("isGroup"):
        return None

    phone = normalize_phone(chat_id.split("@")[0])
    if not phone:
        return None

    body = _body(data)
    wa_id = _message_id(data)
    timestamp = _timestamp(data)
    direction = "outbound" if from_me else "inbound"
    dedupe = f"wpp:{wa_id}" if wa_id else "hash:" + hashlib.sha1(
        f"{phone}|{direction}|{timestamp}|{body}".encode("utf-8")
    ).hexdigest()

    return {
        "dedupe_key": dedupe,
        "wa_message_id": wa_id or None,
        "phone": phone,
        "direction": direction,
        "body": body,
        "media_url": data.get("mediaUrl") or data.get("fileUrl"),
        "status": data.get("ack") or data.get("status"),
        "source": "wppconnect",
        "created_at": timestamp,
        "raw": item,
    }


def parse_webhook(payload: dict[str, Any]) -> list[dict[str, Any]]:
    event = str(payload.get("event") or payload.get("type") or "").lower()
    if event not in {"onmessage", "message", "onmessagecreate"}:
        return []

    raw_data = payload.get("data") or payload.get("message") or payload
    items = raw_data if isinstance(raw_data, list) else [raw_data]
    messages: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        message = parse_message(item)
        if message:
            messages.append(message)
    return messages