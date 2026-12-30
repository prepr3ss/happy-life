#!/usr/bin/env python3
"""Serve the generated dashboard locally for Cloudflare Tunnel ingress."""

from __future__ import annotations

import argparse
import base64
import hmac
import json
import os
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import google_sheet_connect
import inferhub_connect
import message_store
import whatsapp_connection
import wppconnect_webhook

BASE_DIR = Path(__file__).resolve().parent
DASHBOARD_PATH = BASE_DIR / "dashboard.html"
FOLLOWUPS_PATH = BASE_DIR / "data" / "followups.json"
RECOMMENDATIONS_PATH = BASE_DIR / "data" / "recommendations.json"
FOLLOWUP_LOCK = threading.Lock()
FOLLOWUP_STATUSES = {"new", "contacted", "followed_up", "not_interested", "closed"}
MAX_FOLLOWUP_BODY = 64 * 1024
MAX_WEBHOOK_BODY = 2 * 1024 * 1024
WEBHOOK_SECRET = os.environ.get("WPPCONNECT_WEBHOOK_SECRET", "")

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _read_followups_unlocked() -> dict[str, dict[str, object]]:
    if not FOLLOWUPS_PATH.exists():
        return {}
    try:
        data = json.loads(FOLLOWUPS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(key): value for key, value in data.items() if isinstance(value, dict)}


def _write_followups_unlocked(data: dict[str, dict[str, object]]) -> None:
    FOLLOWUPS_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = FOLLOWUPS_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, FOLLOWUPS_PATH)


def read_followups() -> dict[str, dict[str, object]]:
    with FOLLOWUP_LOCK:
        return _read_followups_unlocked()


def update_followup(key: str, status: str, note: str) -> dict[str, object]:
    with FOLLOWUP_LOCK:
        data = _read_followups_unlocked()
        if status == "new" and not note:
            data.pop(key, None)
            entry: dict[str, object] = {"status": "new", "note": "", "updated_at": None}
        else:
            entry = {
                "status": status,
                "note": note,
                "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            }
            data[key] = entry
        _write_followups_unlocked(data)
        return entry


def validate_followup_payload(payload: object) -> tuple[str, str, str]:
    if not isinstance(payload, dict):
        raise ValueError("Payload must be a JSON object.")
    key = payload.get("id") or payload.get("key")
    if not isinstance(key, str) or not key.strip() or len(key) > 128:
        raise ValueError("Invalid follow-up id.")
    status = payload.get("status", "new")
    if status not in FOLLOWUP_STATUSES:
        raise ValueError("Invalid follow-up status.")
    note = payload.get("note", "")
    if not isinstance(note, str):
        raise ValueError("Note must be text.")
    return key.strip(), status, note[:1000]


def auth_enabled() -> bool:
    return bool(os.environ.get("DASHBOARD_USER") or os.environ.get("DASHBOARD_PASS"))


def auth_is_valid(header: str | None) -> bool:
    if not auth_enabled():
        return True
    expected_user = os.environ.get("DASHBOARD_USER", "")
    expected_pass = os.environ.get("DASHBOARD_PASS", "")
    if not header or not header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:]).decode("utf-8")
        user, password = decoded.split(":", 1)
    except (ValueError, UnicodeDecodeError):
        return False
    return hmac.compare_digest(user, expected_user) and hmac.compare_digest(password, expected_pass)


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "InsuranceLeadDashboard/1.0"

    def log_message(self, format: str, *args: object) -> None:
        sys.stdout.write("%s - %s\n" % (self.address_string(), format % args))
        sys.stdout.flush()

    def send_common_headers(self, content_type: str, status: int, length: int) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self' data: blob:; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "connect-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()

    def send_json(self, payload: dict[str, object], status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_common_headers("application/json; charset=utf-8", status, len(body))
        self.wfile.write(body)

    def send_text(self, text: str, status: int = 200) -> None:
        body = text.encode("utf-8")
        self.send_common_headers("text/plain; charset=utf-8", status, len(body))
        self.wfile.write(body)

    def require_auth(self) -> bool:
        if auth_is_valid(self.headers.get("Authorization")):
            return True
        body = b"Authentication required.\n"
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Insurance Dashboard", charset="UTF-8"')
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return False

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/health":
            self.send_json({"status": "ok", "dashboard": DASHBOARD_PATH.exists()})
            return

        if path == "/api/followups":
            if not self.require_auth():
                return
            self.send_json(read_followups())
            return

        if path == "/api/google/status":
            if not self.require_auth():
                return
            self.send_json(google_sheet_connect.connection_status())
            return

        if path == "/api/whatsapp/status":
            if not self.require_auth():
                return
            self.send_json(whatsapp_connection.status())
            return

        if path == "/api/inferhub/status":
            if not self.require_auth():
                return
            self.send_json(inferhub_connect.status())
            return

        if path == "/api/recommendations":
            if not self.require_auth():
                return
            if RECOMMENDATIONS_PATH.exists():
                try:
                    payload = json.loads(RECOMMENDATIONS_PATH.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    payload = {"generated_at": None, "count": 0, "items": []}
            else:
                payload = {"generated_at": None, "count": 0, "items": []}
            self.send_json(payload)
            return

        if path == "/api/conversations":
            if not self.require_auth():
                return
            query = parse_qs(parsed.query)
            try:
                limit = int(query.get("limit", ["100"])[0])
            except ValueError:
                limit = 100
            search = (query.get("search", [""])[0] or "").strip()
            conversations = message_store.list_conversations(limit=limit, search=search)
            self.send_json({"conversations": conversations, "count": len(conversations)})
            return

        if path.startswith("/api/conversations/"):
            if not self.require_auth():
                return
            phone = unquote(path[len("/api/conversations/"):])
            if not phone:
                self.send_json({"error": "Phone is required."}, 400)
                return
            query = parse_qs(parsed.query)
            try:
                limit = int(query.get("limit", ["100"])[0])
            except ValueError:
                limit = 100
            messages = message_store.list_messages(phone, limit=limit)
            self.send_json({"phone": message_store.normalize_phone(phone), "messages": messages})
            return

        if path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            return

        if path not in ("/", "/dashboard", "/dashboard.html"):
            self.send_text("Not found.\n", 404)
            return

        if not self.require_auth():
            return

        if not DASHBOARD_PATH.exists():
            self.send_text(
                "Dashboard is not built yet. Run: python build_dashboard.py\n",
                503,
            )
            return

        body = DASHBOARD_PATH.read_bytes()
        self.send_common_headers("text/html; charset=utf-8", 200, len(body))
        self.wfile.write(body)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/whatsapp/webhook":
            self.handle_whatsapp_webhook(parsed)
            return

        if path in ("/api/google/worksheets", "/api/google/connect"):
            self.handle_google_connect(path)
            return

        if path in ("/api/whatsapp/start", "/api/whatsapp/close", "/api/whatsapp/logout"):
            if not self.require_auth():
                return
            action = path.rsplit("/", 1)[-1]
            handler = {
                "start": whatsapp_connection.start,
                "close": whatsapp_connection.close,
                "logout": whatsapp_connection.logout,
            }[action]
            self.send_json(handler())
            return

        if path == "/api/inferhub/connect":
            self.handle_inferhub_connect()
            return

        if path != "/api/followups":
            self.send_text("Not found.\n", 404)
            return
        if not self.require_auth():
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_json({"error": "Invalid Content-Length."}, 400)
            return
        if length <= 0:
            self.send_json({"error": "Request body is required."}, 400)
            return
        if length > MAX_FOLLOWUP_BODY:
            self.send_json({"error": "Request body is too large."}, 413)
            return

        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            key, status, note = validate_followup_payload(payload)
            entry = update_followup(key, status, note)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json({"error": "Invalid JSON."}, 400)
            return
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
            return
        except OSError as exc:
            self.send_json({"error": f"Could not save follow-up: {exc}"}, 500)
            return

        self.send_json({"ok": True, "followup": entry})

    def handle_inferhub_connect(self) -> None:
        if not self.require_auth():
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_json({"error": "Invalid Content-Length."}, 400)
            return
        if length <= 0:
            self.send_json({"error": "Request body is required."}, 400)
            return
        if length > MAX_FOLLOWUP_BODY:
            self.send_json({"error": "Request body is too large."}, 413)
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json({"error": "Invalid JSON."}, 400)
            return

        try:
            result = inferhub_connect.save(
                str(payload.get("api_key") or ""),
                str(payload.get("base_url") or ""),
                str(payload.get("model") or ""),
            )
            self.send_json({"ok": True, **result})
        except inferhub_connect.InferHubConnectError as exc:
            self.send_json({"error": str(exc)}, 400)
        except Exception as exc:
            self.send_json({"error": f"InferHub connection failed: {str(exc)[:300]}"}, 500)

    def handle_google_connect(self, path: str) -> None:
        if not self.require_auth():
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_json({"error": "Invalid Content-Length."}, 400)
            return
        if length <= 0:
            self.send_json({"error": "Request body is required."}, 400)
            return
        if length > MAX_FOLLOWUP_BODY:
            self.send_json({"error": "Request body is too large."}, 413)
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json({"error": "Invalid JSON."}, 400)
            return

        status = google_sheet_connect.connection_status()
        email = status.get("service_account_email")
        try:
            if path == "/api/google/worksheets":
                sheet_id = google_sheet_connect.extract_sheet_id(payload.get("url"))
                if not sheet_id:
                    raise google_sheet_connect.GoogleConnectError("Paste a Google Sheet URL or Sheet ID.")
                worksheets = google_sheet_connect.list_worksheets(
                    sheet_id, google_sheet_connect.credentials_path()
                )
                self.send_json(
                    {
                        "ok": True,
                        "sheet_id": sheet_id,
                        "worksheets": worksheets,
                        "service_account_email": email,
                    }
                )
                return
            result = google_sheet_connect.connect_sheet(
                str(payload.get("url") or ""),
                str(payload.get("worksheet") or ""),
            )
            self.send_json({"ok": True, **result})
        except google_sheet_connect.GoogleConnectError as exc:
            self.send_json(
                {
                    "error": str(exc),
                    "service_account_email": email,
                },
                400,
            )
        except Exception as exc:
            self.send_json(
                {
                    "error": f"Google connection failed: {str(exc)[:300]}",
                    "service_account_email": email,
                },
                500,
            )

    def handle_whatsapp_webhook(self, parsed) -> None:
        if WEBHOOK_SECRET:
            token = parse_qs(parsed.query).get("token", [""])[0]
            if not hmac.compare_digest(token, WEBHOOK_SECRET):
                self.send_json({"error": "Invalid webhook token."}, 401)
                return
        elif self.client_address[0] not in ("127.0.0.1", "::1"):
            self.send_json({"error": "Webhook is local only."}, 403)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_json({"error": "Invalid Content-Length."}, 400)
            return
        if length <= 0:
            self.send_json({"error": "Request body is required."}, 400)
            return
        if length > MAX_WEBHOOK_BODY:
            self.send_json({"error": "Request body is too large."}, 413)
            return

        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json({"error": "Invalid JSON."}, 400)
            return

        messages = wppconnect_webhook.parse_webhook(payload)
        stored = 0
        opt_outs = 0
        for message in messages:
            if message_store.insert_message(message):
                stored += 1
            if message.get("direction") == "inbound" and wppconnect_webhook.is_opt_out(message.get("body", "")):
                message_store.add_opt_out(message.get("phone", ""), message.get("body", ""))
                opt_outs += 1

        self.send_json(
            {
                "ok": True,
                "received": len(messages),
                "stored": stored,
                "opt_outs": opt_outs,
            }
        )

    def do_HEAD(self) -> None:
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if self.path not in ("/", "/dashboard", "/dashboard.html", "/health"):
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8" if self.path != "/health" else "application/json")
        self.end_headers()


def main() -> int:
    parser = argparse.ArgumentParser(description="Serve the Insurance Lead Scoring dashboard.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address. Keep 127.0.0.1 when using Cloudflare Tunnel.")
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on.")
    args = parser.parse_args()

    if not DASHBOARD_PATH.exists():
        print("WARNING: dashboard.html does not exist yet. Run: python build_dashboard.py", file=sys.stderr)

    message_store.init_db()
    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    print(f"Insurance dashboard serving at http://{args.host}:{args.port}")
    print("Health check: /health")
    print("WhatsApp webhook: /api/whatsapp/webhook")
    if auth_enabled():
        print("HTTP Basic Auth is enabled.")
    else:
        print("HTTP Basic Auth is disabled. Use Cloudflare Access to protect PII.")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())