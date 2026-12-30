from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import requests

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "data" / "inferhub.json"


def load_saved_config(path: Path = CONFIG_PATH) -> dict[str, str]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return {key: str(value) for key, value in payload.items() if value}


class InferHubClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: int = 60,
    ) -> None:
        saved = load_saved_config()
        self.api_key = api_key or saved.get("api_key") or os.environ.get("INFERHUB_API_KEY", "")
        self.base_url = (
            base_url
            or saved.get("base_url")
            or os.environ.get("INFERHUB_BASE_URL")
            or "https://api.inferhub.dev/v1"
        ).rstrip("/")
        self.model = (
            model
            or saved.get("model")
            or os.environ.get("INFERHUB_MODEL")
            or "alicn/deepseek-v4.1-flash-1017"
        )
        self.timeout = timeout

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def test(self) -> bool:
        if not self.enabled:
            return False
        try:
            response = requests.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "temperature": 0,
                    "max_tokens": 5,
                    "messages": [{"role": "user", "content": "Reply with OK."}],
                },
                timeout=30,
            )
        except requests.RequestException:
            return False
        return response.status_code < 400

    def draft(self, context: dict[str, Any]) -> dict[str, str] | None:
        if not self.enabled:
            return None
        system = (
            "You are a careful Indonesian insurance sales assistant. "
            "Write a short, polite WhatsApp follow-up message in Indonesian. "
            "Use only the provided context. Do not mention medical history, disease, "
            "guaranteed returns, or exact prices. Do not invent product benefits. "
            "Keep the message under 60 words and include one clear question or CTA. "
            "Return only JSON with keys reason and message."
        )
        response = requests.post(
            f"{self.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "temperature": 0.3,
                "max_tokens": 300,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
                ],
            },
            timeout=self.timeout,
        )
        if response.status_code >= 400:
            return None
        payload = response.json()
        choices = payload.get("choices") if isinstance(payload, dict) else None
        if not choices:
            return None
        content = choices[0].get("message", {}).get("content", "")
        if not isinstance(content, str):
            return None
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.I)
        try:
            result = json.loads(content)
        except json.JSONDecodeError:
            return None
        if not isinstance(result, dict):
            return None
        reason = str(result.get("reason") or "").strip()
        message = str(result.get("message") or "").strip()
        if not reason or not message or len(message) > 600:
            return None
        return {"reason": reason, "message": message}