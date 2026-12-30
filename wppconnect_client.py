from __future__ import annotations

import os
from typing import Any
from urllib.parse import quote

import requests

from message_store import normalize_phone


class WppConnectError(RuntimeError):
    pass


def chat_id(phone: str) -> str:
    if "@" in phone:
        return phone
    normalized = normalize_phone(phone)
    if normalized.startswith("0"):
        normalized = "62" + normalized[1:]
    return f"{normalized}@c.us"


class WppConnectClient:
    def __init__(
        self,
        base_url: str | None = None,
        session: str | None = None,
        secret: str | None = None,
        timeout: int = 60,
    ) -> None:
        self.base_url = (base_url or os.environ.get("WPPCONNECT_BASE_URL", "http://127.0.0.1:21465")).rstrip("/")
        self.session_name = session or os.environ.get("WPPCONNECT_SESSION", "allianz")
        self.secret = (
            secret
            or os.environ.get("WPPCONNECT_SECRET")
            or os.environ.get("SECRET_KEY")
            or ""
        )
        self.timeout = timeout
        self._token: str | None = None
        self._http = requests.Session()

    def _generate_token(self) -> str:
        if not self.secret:
            raise WppConnectError("WPPCONNECT_SECRET is not configured.")
        response = self._http.post(
            f"{self.base_url}/api/{quote(self.session_name)}/{quote(self.secret)}/generate-token",
            timeout=self.timeout,
        )
        if response.status_code >= 400:
            raise WppConnectError(f"Token generation failed: HTTP {response.status_code}")
        payload = response.json()
        token = payload.get("token") if isinstance(payload, dict) else None
        if not token:
            raise WppConnectError("Token generation returned no token.")
        self._token = str(token)
        return self._token

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        if not self._token:
            self._generate_token()
        headers = {"Authorization": f"Bearer {self._token}"}
        response = self._http.request(
            method,
            f"{self.base_url}{path}",
            headers=headers,
            timeout=self.timeout,
            **kwargs,
        )
        if response.status_code == 401:
            self._generate_token()
            headers = {"Authorization": f"Bearer {self._token}"}
            response = self._http.request(
                method,
                f"{self.base_url}{path}",
                headers=headers,
                timeout=self.timeout,
                **kwargs,
            )
        if response.status_code >= 400:
            raise WppConnectError(f"WPPConnect request failed: HTTP {response.status_code}")
        if not response.content:
            return None
        return response.json()

    def session_state(self) -> Any:
        return self._request("GET", f"/api/{quote(self.session_name)}/status-session")

    def start_session(self) -> Any:
        return self._request(
            "POST",
            f"/api/{quote(self.session_name)}/start-session",
            json={"waitQrCode": False},
        )

    def close_session(self) -> Any:
        return self._request("POST", f"/api/{quote(self.session_name)}/close-session")

    def logout_session(self) -> Any:
        return self._request("POST", f"/api/{quote(self.session_name)}/logout-session")

    def status(self) -> Any:
        return self.session_state()

    def all_chats(self) -> list[dict[str, Any]]:
        return self._as_list(
            self._request("GET", f"/api/{quote(self.session_name)}/all-chats")
        )

    def all_messages(self, phone: str) -> list[dict[str, Any]]:
        identifier = quote(chat_id(phone), safe="")
        return self._as_list(
            self._request("GET", f"/api/{quote(self.session_name)}/all-messages-in-chat/{identifier}")
        )

    def load_messages(self, phone: str) -> list[dict[str, Any]]:
        identifier = quote(chat_id(phone), safe="")
        return self._as_list(
            self._request("GET", f"/api/{quote(self.session_name)}/load-messages-in-chat/{identifier}")
        )

    def get_messages(self, phone: str, count: int = 100) -> list[dict[str, Any]]:
        identifier = quote(chat_id(phone), safe="")
        return self._as_list(
            self._request(
                "GET",
                f"/api/{quote(self.session_name)}/get-messages/{identifier}",
                params={"count": count},
            )
        )

    @staticmethod
    def _as_list(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        if isinstance(payload, dict):
            for key in ("messages", "response", "data", "result"):
                value = payload.get(key)
                if isinstance(value, list):
                    return [item for item in value if isinstance(item, dict)]
        return []