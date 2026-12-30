from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "crm.sqlite"


def normalize_phone(value: Any) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    if digits.startswith("62"):
        digits = "0" + digits[2:]
    elif digits.startswith("8"):
        digits = "0" + digits
    return digits


def connect(path: Path | None = None) -> sqlite3.Connection:
    database = path or DB_PATH
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=15000")
    return connection


@contextmanager
def session(path: Path | None = None):
    connection = connect(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_db(path: Path | None = None) -> None:
    with session(path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dedupe_key TEXT NOT NULL UNIQUE,
                wa_message_id TEXT,
                phone TEXT NOT NULL,
                prospect_key TEXT,
                direction TEXT NOT NULL,
                body TEXT NOT NULL,
                media_url TEXT,
                status TEXT,
                source TEXT NOT NULL DEFAULT 'wppconnect',
                created_at TEXT NOT NULL,
                raw_json TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_messages_phone_created
                ON messages(phone, created_at);

            CREATE INDEX IF NOT EXISTS idx_messages_prospect
                ON messages(prospect_key);

            CREATE TABLE IF NOT EXISTS opt_outs (
                phone TEXT PRIMARY KEY,
                reason TEXT,
                created_at TEXT NOT NULL
            );
            """
        )


def make_dedupe_key(message: dict[str, Any]) -> str:
    wa_id = message.get("wa_message_id")
    if wa_id:
        return f"wpp:{wa_id}"
    source = "|".join(
        str(message.get(key) or "")
        for key in ("phone", "direction", "created_at", "body")
    )
    return "hash:" + hashlib.sha1(source.encode("utf-8")).hexdigest()


def insert_message(message: dict[str, Any], path: Path | None = None) -> bool:
    payload = dict(message)
    payload["dedupe_key"] = payload.get("dedupe_key") or make_dedupe_key(payload)
    payload["phone"] = normalize_phone(payload.get("phone"))
    if not payload["phone"]:
        return False
    with session(path) as connection:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO messages
                (dedupe_key, wa_message_id, phone, prospect_key, direction,
                 body, media_url, status, source, created_at, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload["dedupe_key"],
                payload.get("wa_message_id"),
                payload["phone"],
                payload.get("prospect_key"),
                payload.get("direction") or "inbound",
                payload.get("body") or "",
                payload.get("media_url"),
                payload.get("status"),
                payload.get("source") or "wppconnect",
                payload.get("created_at") or datetime.now(timezone.utc).isoformat(),
                json.dumps(payload.get("raw"), ensure_ascii=False) if payload.get("raw") is not None else None,
            ),
        )
        return cursor.rowcount > 0


def add_opt_out(phone: str, reason: str = "", path: Path | None = None) -> None:
    normalized = normalize_phone(phone)
    if not normalized:
        return
    with session(path) as connection:
        connection.execute(
            """
            INSERT INTO opt_outs (phone, reason, created_at)
            VALUES (?, ?, ?)
            ON CONFLICT(phone) DO UPDATE SET
                reason = excluded.reason,
                created_at = excluded.created_at
            """,
            (normalized, reason, datetime.now(timezone.utc).isoformat()),
        )


def is_opted_out(phone: str, path: Path | None = None) -> bool:
    normalized = normalize_phone(phone)
    if not normalized:
        return False
    with session(path) as connection:
        row = connection.execute(
            "SELECT 1 FROM opt_outs WHERE phone = ? LIMIT 1", (normalized,)
        ).fetchone()
        return row is not None


def list_conversations(
    limit: int = 100,
    offset: int = 0,
    search: str = "",
    path: Path | None = None,
) -> list[dict[str, Any]]:
    with session(path) as connection:
        where = "WHERE m.phone != ''"
        params: list[Any] = []
        if search:
            where += " AND (m.phone LIKE ? OR EXISTS (SELECT 1 FROM messages s WHERE s.phone = m.phone AND s.body LIKE ?))"
            params.extend([f"%{search}%", f"%{search}%"])
        rows = connection.execute(
            f"""
            SELECT
                m.phone,
                COUNT(*) AS message_count,
                MAX(m.created_at) AS last_at,
                (
                    SELECT body FROM messages last_body
                    WHERE last_body.phone = m.phone
                    ORDER BY last_body.created_at DESC, last_body.id DESC
                    LIMIT 1
                ) AS last_body,
                (
                    SELECT direction FROM messages last_direction
                    WHERE last_direction.phone = m.phone
                    ORDER BY last_direction.created_at DESC, last_direction.id DESC
                    LIMIT 1
                ) AS last_direction
            FROM messages m
            {where}
            GROUP BY m.phone
            ORDER BY last_at DESC
            LIMIT ? OFFSET ?
            """,
            (*params, max(1, min(limit, 500)), max(0, offset)),
        )
        return [dict(row) for row in rows]


def list_messages(
    phone: str,
    limit: int = 100,
    path: Path | None = None,
) -> list[dict[str, Any]]:
    normalized = normalize_phone(phone)
    if not normalized:
        return []
    with session(path) as connection:
        rows = connection.execute(
            """
            SELECT * FROM (
                SELECT * FROM messages
                WHERE phone = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
            )
            ORDER BY created_at ASC, id ASC
            """,
            (normalized, max(1, min(limit, 500))),
        )
        return [dict(row) for row in rows]


def message_count(path: Path | None = None) -> int:
    with session(path) as connection:
        row = connection.execute("SELECT COUNT(*) AS count FROM messages").fetchone()
        return int(row["count"]) if row else 0