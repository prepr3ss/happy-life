# Happy Life WhatsApp Service

Read-only WPPConnect Server for the Happy Life lead dashboard.

This service is used only to:

- pair a WhatsApp number by QR
- read chats and message history
- send inbound message events to the Python dashboard webhook

It is **not** used by the dashboard to send messages to prospects.

## Requirements

- Node.js **22.22.2**
- Chromium or Google Chrome
- npm

WPPConnect Server uses WhatsApp Web. The account should be a **dedicated number**, not a primary personal number.

## Install on Windows/local

```powershell
cd whatsapp
npm ci
Copy-Item .env.example .env
```

Edit `.env`:

- set a long random `SECRET_KEY`
- keep `TOKEN_STORE_TYPE=file`
- keep the webhook at `http://127.0.0.1:8000/api/whatsapp/webhook`

Start:

```powershell
npm start
```

Open the local Manager:

```text
http://127.0.0.1:21465/manager/
```

Create session `allianz`, scan the QR, and wait for the session to connect.

API docs:

```text
http://127.0.0.1:21465/api-docs
```

## Install on Linux VPS

Use Node 22.22.2, then:

```bash
cd /opt/happy-life/whatsapp
npm ci
cp .env.example .env
nano .env
chmod +x start.sh
./start.sh
```

The systemd unit is at:

```text
deploy/systemd/happy-life-whatsapp.service
```

Access the Manager through an SSH tunnel, never by exposing port `21465` publicly:

```bash
ssh -L 21465:127.0.0.1:21465 happy-life@your-vps
```

Then open `http://127.0.0.1:21465/manager/` on your computer.

## Session data

These directories are created at runtime and must not be committed:

```text
whatsapp/tokens/
whatsapp/userDataDir/
```

Back them up if you need to preserve the WhatsApp session. If the session is lost, scan the QR again.

## Read-only policy

Do not call the WPPConnect send-message endpoints from the dashboard. The dashboard will only call read endpoints and the inbound webhook will be used for new messages.

The API itself still exposes sending endpoints because WPPConnect Server is a general-purpose server. Keep it bound to `127.0.0.1` and do not expose it through Cloudflare Tunnel.

## Python inbox

`serve.py` provides:

```text
POST /api/whatsapp/webhook
GET  /api/conversations
GET  /api/conversations/{phone}
```

New messages are stored in `data/crm.sqlite`. Duplicate WhatsApp message IDs are ignored. STOP/berhenti messages are recorded as opt-outs.

Backfill old history from WPPConnect:

```bash
python backfill_whatsapp.py --limit 10 --load-older
```

The script reads the WPPConnect secret from `WPPCONNECT_SECRET` or `SECRET_KEY`.

The current WhatsApp inbox is backend-only. The conversation/recommendation dashboard UI is the next phase.

## Chromium troubleshooting

If WPPConnect cannot launch Chromium:

1. Install Google Chrome or Chromium.
2. Set `PUPPETEER_EXECUTABLE_PATH` to the browser binary if needed.
3. Run as a non-root user where possible.
4. If the VPS blocks Chromium sandboxing, verify the browser can start before changing sandbox settings.

## Security

- Keep `.env` private.
- Keep `tokens/` and `userDataDir/` private.
- Do not expose port `21465`.
- Use a dedicated WhatsApp number.
- WPPConnect is unofficial and can carry account restriction risk.
