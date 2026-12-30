from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.google.json"
DEFAULT_CREDENTIALS = BASE_DIR / "credentials" / "google-service-account.json"


class GoogleConnectError(RuntimeError):
    pass


def extract_sheet_id(value: Any) -> str:
    text = str(value or "").strip()
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", text)
    return match.group(1) if match else text


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        return {}
    try:
        payload = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def credentials_path(config: dict[str, Any] | None = None) -> Path:
    payload = config if config is not None else load_config()
    value = payload.get("credentials_file") or "credentials/google-service-account.json"
    path = Path(str(value))
    return path if path.is_absolute() else BASE_DIR / path


def service_account_email(path: Path | None = None) -> str | None:
    target = path or credentials_path()
    if not target.exists():
        return None
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    email = payload.get("client_email")
    return str(email) if email else None


def list_worksheets(sheet_id: str, target: Path | None = None) -> list[str]:
    try:
        import gspread
        from google.oauth2.service_account import Credentials
    except ImportError as exc:
        raise GoogleConnectError(
            "Google Sheets support is not installed. Run: pip install -r requirements-google.txt"
        ) from exc

    credentials_file = target or credentials_path()
    if not credentials_file.exists():
        raise GoogleConnectError(
            "Google service account JSON is missing on the server. Ask the administrator to place it in credentials/google-service-account.json."
        )

    credentials = Credentials.from_service_account_file(
        str(credentials_file),
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
    )
    client = gspread.authorize(credentials)
    try:
        spreadsheet = client.open_by_key(sheet_id)
        return [worksheet.title for worksheet in spreadsheet.worksheets()]
    except Exception as exc:
        message = str(exc)
        if "PERMISSION_DENIED" in message or "403" in message:
            raise GoogleConnectError(
                "The Google Sheet is not shared with the service account. "
                "Share it as Viewer with the service-account email shown in the dashboard."
            ) from exc
        if "NOT_FOUND" in message or "404" in message:
            raise GoogleConnectError("Google Sheet not found. Check the URL.") from exc
        raise GoogleConnectError(f"Could not open Google Sheet: {message[:300]}") from exc


def connection_status() -> dict[str, Any]:
    config = load_config()
    target = credentials_path(config)
    email = service_account_email(target)
    last_build = None
    dashboard_data = BASE_DIR / "data" / "dashboard_data.json"
    if dashboard_data.exists():
        try:
            payload = json.loads(dashboard_data.read_text(encoding="utf-8"))
            last_build = {
                "generated_at": payload.get("generated_at"),
                "source_file": payload.get("source_file"),
                "total_responses": (payload.get("summary") or {}).get("total_responses"),
            }
        except (OSError, json.JSONDecodeError):
            last_build = None
    return {
        "configured": bool(config.get("sheet_id")),
        "sheet_id": config.get("sheet_id"),
        "worksheet": config.get("worksheet"),
        "credentials_present": target.exists(),
        "credentials_file": str(target.relative_to(BASE_DIR)) if target.is_relative_to(BASE_DIR) else str(target),
        "service_account_email": email,
        "last_build": last_build,
    }


def connect_sheet(sheet_url: str, worksheet: str) -> dict[str, Any]:
    sheet_id = extract_sheet_id(sheet_url)
    if not sheet_id:
        raise GoogleConnectError("Paste a Google Sheet URL or Sheet ID.")
    worksheet = str(worksheet or "").strip()
    if not worksheet:
        raise GoogleConnectError("Choose a worksheet.")
    target = credentials_path()
    worksheets = list_worksheets(sheet_id, target)
    if worksheet not in worksheets:
        raise GoogleConnectError(
            f"Worksheet '{worksheet}' was not found. Available: {', '.join(worksheets)}"
        )
    config = {
        "sheet_id": sheet_id,
        "worksheet": worksheet,
        "credentials_file": "credentials/google-service-account.json",
    }
    temporary = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
    temporary.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, CONFIG_PATH)
    return connection_status()