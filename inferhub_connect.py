from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from inferhub_client import CONFIG_PATH, InferHubClient, load_saved_config

DEFAULT_BASE_URL = "https://api.inferhub.dev/v1"
DEFAULT_MODEL = "alicn/deepseek-v4.1-flash-1017"


class InferHubConnectError(RuntimeError):
    pass


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "••••"
    return f"••••{key[-4:]}"


def status() -> dict[str, Any]:
    saved = load_saved_config()
    client = InferHubClient()
    return {
        "configured": bool(client.api_key),
        "enabled": client.enabled,
        "masked_key": mask_key(client.api_key),
        "base_url": client.base_url,
        "model": client.model,
        "key_source": "saved" if saved.get("api_key") else ("env" if os.environ.get("INFERHUB_API_KEY") else "none"),
    }


def save(api_key: str, base_url: str, model: str) -> dict[str, Any]:
    saved = load_saved_config()
    key = str(api_key or "").strip() or saved.get("api_key") or os.environ.get("INFERHUB_API_KEY", "")
    base = str(base_url or "").strip() or saved.get("base_url") or DEFAULT_BASE_URL
    selected_model = str(model or "").strip() or saved.get("model") or DEFAULT_MODEL
    if not key:
        raise InferHubConnectError("InferHub API key is required.")
    if not base.startswith(("http://", "https://")):
        raise InferHubConnectError("InferHub base URL must start with http:// or https://.")
    if not selected_model:
        raise InferHubConnectError("InferHub model is required.")

    client = InferHubClient(api_key=key, base_url=base, model=selected_model)
    if not client.test():
        raise InferHubConnectError(
            "InferHub connection test failed. Check the API key, base URL, and model."
        )

    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {"api_key": key, "base_url": base.rstrip("/"), "model": selected_model}
    temporary = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if os.name != "nt":
        os.chmod(temporary, 0o600)
    os.replace(temporary, CONFIG_PATH)
    return status()