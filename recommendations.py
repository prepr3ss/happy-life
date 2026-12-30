from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import message_store
from inferhub_client import InferHubClient

BASE_DIR = Path(__file__).resolve().parent
DASHBOARD_PATH = BASE_DIR / "data" / "dashboard_data.json"
FOLLOWUPS_PATH = BASE_DIR / "data" / "followups.json"
DB_PATH = BASE_DIR / "data" / "crm.sqlite"


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.combine(date.fromisoformat(text[:10]), datetime.min.time())
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def days_since(value: Any, now: datetime | None = None) -> int | None:
    parsed = parse_datetime(value)
    if not parsed:
        return None
    current = now or datetime.now(timezone.utc)
    return max(0, (current - parsed).days)


def first_name(name: str) -> str:
    clean = " ".join(str(name or "").split())
    return clean.split(" ")[0] if clean else "Bapak/Ibu"


def budget_band(value: Any) -> str:
    try:
        amount = int(value)
    except (TypeError, ValueError):
        return "belum jelas"
    if amount >= 2_000_000:
        return "di atas Rp 2 juta"
    if amount >= 1_000_000:
        return "Rp 1–2 juta"
    if amount >= 500_000:
        return "Rp 500 ribu–1 juta"
    return "di bawah Rp 500 ribu"


def template_message(row: dict[str, Any], awaiting_reply: bool) -> str:
    name = first_name(row.get("name", ""))
    product = row.get("product") or "asuransi"
    if awaiting_reply:
        return (
            f"Halo Bapak/Ibu {name}, terima kasih sudah membalas. "
            f"Saya bantu jelaskan pilihan proteksi {product} yang sesuai kebutuhan. "
            "Apakah saya boleh mengirimkan ringkasan manfaatnya?"
        )
    status = row.get("default_status") or ""
    if status == "Hot":
        return (
            f"Halo Bapak/Ibu {name}, terima kasih sudah mengisi form perhitungan premi. "
            f"Saya ingin membantu menyesuaikan pilihan proteksi {product} untuk kebutuhan Anda. "
            "Apakah saya boleh mengirimkan ringkasan manfaatnya?"
        )
    return (
        f"Halo Bapak/Ibu {name}, terima kasih sudah mengisi form. "
        f"Saya ingin memastikan apakah Anda masih ingin dibantu mencari pilihan proteksi {product}?"
    )


def build_recommendations(
    dashboard_path: Path = DASHBOARD_PATH,
    db_path: Path = DB_PATH,
    followups_path: Path = FOLLOWUPS_PATH,
    limit: int = 15,
    use_llm: bool = True,
    inferhub: InferHubClient | None = None,
) -> dict[str, Any]:
    dashboard = load_json(dashboard_path, {})
    rows = dashboard.get("rows") if isinstance(dashboard, dict) else None
    if not isinstance(rows, list):
        rows = []
    followups = load_json(followups_path, {})
    if not isinstance(followups, dict):
        followups = {}
    message_store.init_db(db_path)
    conversations = {
        item["phone"]: item
        for item in message_store.list_conversations(limit=500, path=db_path)
    }
    now = datetime.now(timezone.utc)
    candidates: list[dict[str, Any]] = []

    for row in rows:
        if not isinstance(row, dict):
            continue
        phone = message_store.normalize_phone(row.get("phone"))
        if not phone:
            continue
        status = str(row.get("default_status") or "")
        conversation = conversations.get(phone)
        awaiting_reply = bool(conversation and conversation.get("last_direction") == "inbound")
        if status not in {"Hot", "Warm"} and not awaiting_reply:
            continue
        followup = followups.get(str(row.get("key") or ""), {})
        followup_status = str(followup.get("status") or "new")
        if followup_status in {"not_interested", "closed", "followed_up"}:
            continue
        if followup_status == "contacted":
            contacted_days = days_since(followup.get("updated_at"), now)
            if contacted_days is not None and contacted_days < 2:
                continue

        priority = 5 if status == "Cold" else 20 if status == "Warm" else 40
        if awaiting_reply:
            priority += 50
        response_days = days_since(row.get("response_date"), now)
        if response_days is not None and response_days <= 2:
            priority += 15
        try:
            if int(row.get("budget_total") or 0) >= 1_000_000:
                priority += 10
        except (TypeError, ValueError):
            pass
        last_at = conversation.get("last_at") if conversation else None
        waiting_days = days_since(last_at, now) if last_at else response_days
        if not awaiting_reply and waiting_days is not None and waiting_days >= 3:
            priority += 10

        reasons = []
        if awaiting_reply:
            reasons.append("Ada pesan masuk yang belum dibalas.")
        if status == "Hot":
            reasons.append("Lead Hot belum di-follow up.")
        elif status == "Warm" and not awaiting_reply:
            reasons.append("Lead Warm perlu ditindaklanjuti.")
        if response_days is not None and response_days <= 2:
            reasons.append("Lead baru masuk.")
        if not reasons:
            reasons.append("Kandidat follow-up.")

        candidates.append(
            {
                "prospect_key": row.get("key"),
                "name": row.get("name") or "Unnamed prospect",
                "phone": phone,
                "status": status or "Cold",
                "product": row.get("product") or "Other",
                "budget": row.get("budget_total"),
                "priority": min(100, priority),
                "reason": " ".join(reasons),
                "message": template_message(row, awaiting_reply),
                "last_message": conversation.get("last_body") if conversation else "",
                "last_message_at": last_at,
                "last_direction": conversation.get("last_direction") if conversation else None,
                "days_waiting": waiting_days,
                "awaiting_reply": awaiting_reply,
            }
        )

    deduped: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        phone = candidate["phone"]
        current = deduped.get(phone)
        if not current or candidate["priority"] > current["priority"]:
            deduped[phone] = candidate
    items = sorted(deduped.values(), key=lambda item: (-item["priority"], item["name"]))[: max(1, limit)]

    client = inferhub if inferhub is not None else InferHubClient()
    if use_llm and client.enabled:
        for item in items[: min(10, len(items))]:
            draft = client.draft(
                {
                    "name": first_name(item["name"]),
                    "status": item["status"],
                    "product": item["product"],
                    "budget_band": budget_band(item.get("budget")),
                    "reason": item["reason"],
                    "last_message": (item.get("last_message") or "")[:300],
                    "days_waiting": item.get("days_waiting"),
                }
            )
            if draft:
                item["reason"] = draft["reason"]
                item["message"] = draft["message"]
                item["model"] = "inferhub"

    return {
        "generated_at": now.isoformat(),
        "date": now.date().isoformat(),
        "count": len(items),
        "items": items,
    }