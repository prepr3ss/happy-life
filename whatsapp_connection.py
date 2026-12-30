from __future__ import annotations

from typing import Any

from wppconnect_client import WppConnectClient


def _client() -> WppConnectClient:
    return WppConnectClient()


def status() -> dict[str, Any]:
    client = _client()
    try:
        state = client.session_state()
    except Exception as exc:
        return {
            "running": False,
            "connected": False,
            "state": "UNREACHABLE",
            "session": client.session_name,
            "error": str(exc)[:300],
            "qrcode": None,
        }

    if not isinstance(state, dict):
        state = {}
    raw_status = str(state.get("status") or "CLOSED")
    return {
        "running": True,
        "connected": raw_status.upper() == "CONNECTED",
        "state": raw_status,
        "session": client.session_name,
        "qrcode": state.get("qrcode"),
        "version": state.get("version"),
        "error": None,
    }


def start() -> dict[str, Any]:
    client = _client()
    try:
        client.start_session()
    except Exception as exc:
        return {
            "running": False,
            "connected": False,
            "state": "UNREACHABLE",
            "session": client.session_name,
            "error": str(exc)[:300],
            "qrcode": None,
        }
    return status()


def close() -> dict[str, Any]:
    client = _client()
    try:
        client.close_session()
    except Exception as exc:
        return {
            "running": False,
            "connected": False,
            "state": "UNREACHABLE",
            "session": client.session_name,
            "error": str(exc)[:300],
            "qrcode": None,
        }
    return status()


def logout() -> dict[str, Any]:
    client = _client()
    try:
        client.logout_session()
    except Exception as exc:
        return {
            "running": False,
            "connected": False,
            "state": "UNREACHABLE",
            "session": client.session_name,
            "error": str(exc)[:300],
            "qrcode": None,
        }
    return status()