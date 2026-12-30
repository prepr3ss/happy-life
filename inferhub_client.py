from __future__ import annotations

import json
import os
import re
from typing import Any

import requests


class InferHubClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: int = 60,
    ) -> None:
        self.api_key = api_key or os.environ.get("INFERHUB_API_KEY", "")
        self.base_url = (base_url or os.environ.get("INFERHUB_BASE_URL", "https://api.inferhub.dev/v1")).rstrip("/")
        self.model = model or os.environ.get("INFERHUB_MODEL", "alicn/deepseek-v4.1-flash-1017")
        self.timeout = timeout

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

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