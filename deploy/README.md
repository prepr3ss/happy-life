# Happy Life VPS deployment

Target: Ubuntu/Debian VPS, no Docker.

Paths used by the systemd units:

```text
/opt/happy-life                 application
/opt/happy-life/.venv           Python virtualenv
/etc/happy-life                 secrets and environment files
/var/lib/happy-life             optional persistent data (if you move data there)
```

The app is served on `127.0.0.1:8000`; WPPConnect is on `127.0.0.1:21465`. Only the dashboard is exposed through Cloudflare Tunnel.

## 1. Create the user and clone

```bash
sudo useradd --system --create-home --shell /bin/bash happy-life
sudo mkdir -p /opt/happy-life /etc/happy-life
sudo chown -R happy-life:happy-life /opt/happy-life
sudo -u happy-life git clone https://github.com/prepr3ss/happy-life.git /opt/happy-life
```

## 2. Install Python dependencies

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git curl unzip
sudo -u happy-life python3 -m venv /opt/happy-life/.venv
sudo -u happy-life /opt/happy-life/.venv/bin/pip install -r /opt/happy-life/requirements.txt
sudo -u happy-life /opt/happy-life/.venv/bin/pip install -r /opt/happy-life/requirements-google.txt
sudo -u happy-life /opt/happy-life/.venv/bin/pip install -r /opt/happy-life/requirements-whatsapp.txt
```

Copy `config.google.json` and `credentials/google-service-account.json` from your machine with `scp`. These are Git-ignored.

After deployment, users can also connect a Sheet from the dashboard **Google Sheet** button: paste the URL, share the Sheet with the service-account email as Viewer, choose a worksheet, and click Connect. The JSON key never leaves the server.

```bash
sudo chown happy-life:happy-life /opt/happy-life/config.google.json
sudo chown -R happy-life:happy-life /opt/happy-life/credentials
sudo chmod 600 /opt/happy-life/config.google.json /opt/happy-life/credentials/google-service-account.json
```

Build once:

```bash
sudo -u happy-life /opt/happy-life/.venv/bin/python /opt/happy-life/build_dashboard.py --source google
```

## 3. Install Node 22.22.2

WPPConnect Server 2.x declares Node `22.22.2`.

As the `happy-life` user:

```bash
sudo -u happy-life bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash
source ~/.nvm/nvm.sh
nvm install 22.22.2
nvm use 22.22.2
node --version
exit
```

Then install WPPConnect:

```bash
sudo -u happy-life bash -lc 'source ~/.nvm/nvm.sh && cd /opt/happy-life/whatsapp && nvm use 22.22.2 && npm ci'
```

Install Chromium and common browser libraries:

```bash
sudo apt install -y chromium chromium-driver fonts-liberation libnss3 libatk-bridge2.0-0 libgtk-3-0 libgbm1 libasound2
```

If Chromium is not found by Puppeteer, set `PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium` in the WhatsApp environment.

## 4. Configure WPPConnect

```bash
sudo -u happy-life cp /opt/happy-life/whatsapp/.env.example /opt/happy-life/whatsapp/.env
sudo nano /opt/happy-life/whatsapp/.env
```

Set a long random `SECRET_KEY`. Keep:

```env
TOKEN_STORE_TYPE=file
CUSTOM_USER_DATA_DIR=./userDataDir/
WEBHOOK_URL=http://127.0.0.1:8000/api/whatsapp/webhook
WEBHOOK_ALLOWED_URLS=http://127.0.0.1:8000/api/whatsapp/webhook
```

Copy the same values to `/etc/happy-life/whatsapp.env` for systemd, then restrict it:

```bash
sudo cp /opt/happy-life/whatsapp/.env /etc/happy-life/whatsapp.env
sudo chown root:happy-life /etc/happy-life/whatsapp.env
sudo chmod 640 /etc/happy-life/whatsapp.env
```

The dashboard server needs the same WPPConnect secret to proxy WhatsApp status and QR requests. Create:

```bash
sudo sh -c 'cat > /etc/happy-life/dashboard.env <<EOF
WPPCONNECT_BASE_URL=http://127.0.0.1:21465
WPPCONNECT_SESSION=allianz
WPPCONNECT_SECRET=THE_SAME_SECRET_KEY
EOF'
sudo chown root:happy-life /etc/happy-life/dashboard.env
sudo chmod 640 /etc/happy-life/dashboard.env
```

Do not commit `.env`, `tokens/`, or `userDataDir/`.

## 5. Cloudflare Tunnel

Install `cloudflared` on the VPS, then place the tunnel token in a root-readable file:

```bash
sudo install -d -m 700 /etc/happy-life
sudo sh -c 'printf "%s" "YOUR_TUNNEL_TOKEN" > /etc/happy-life/cloudflared.token'
sudo chown root:root /etc/happy-life/cloudflared.token
sudo chmod 600 /etc/happy-life/cloudflared.token
```

The systemd unit uses:

```text
cloudflared tunnel run --token-file /etc/happy-life/cloudflared.token
```

Stop the old Windows Allianz tunnel after the VPS tunnel is healthy, so you do not run duplicate connectors.

## 6. Install systemd units

```bash
sudo cp /opt/happy-life/deploy/systemd/happy-life-dashboard.service /etc/systemd/system/
sudo cp /opt/happy-life/deploy/systemd/happy-life-whatsapp.service /etc/systemd/system/
sudo cp /opt/happy-life/deploy/systemd/happy-life-google-sync.service /etc/systemd/system/
sudo cp /opt/happy-life/deploy/systemd/happy-life-google-sync.timer /etc/systemd/system/
sudo cp /opt/happy-life/deploy/systemd/happy-life-recommendations.service /etc/systemd/system/
sudo cp /opt/happy-life/deploy/systemd/happy-life-recommendations.timer /etc/systemd/system/
sudo cp /opt/happy-life/deploy/systemd/happy-life-cloudflared.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now happy-life-dashboard happy-life-whatsapp happy-life-cloudflared happy-life-google-sync.timer happy-life-recommendations.timer
```

Set the VPS timezone so 08:00 means WIB:

```bash
sudo timedatectl set-timezone Asia/Jakarta
```

Configure InferHub for recommendation drafting:

```bash
sudo sh -c 'cat > /etc/happy-life/recommendations.env <<EOF
INFERHUB_API_KEY=YOUR_KEY
INFERHUB_BASE_URL=https://api.inferhub.dev/v1
INFERHUB_MODEL=alicn/deepseek-v4.1-flash-1017
EOF'
sudo chown root:happy-life /etc/happy-life/recommendations.env
sudo chmod 640 /etc/happy-life/recommendations.env
```

The daily timer writes `data/recommendations.json`. The dashboard **Follow-up** tab reads it. No messages are sent automatically.

You can also configure InferHub from **Connections → InferHub** in the dashboard. The UI tests the key and writes `data/inferhub.json`; the environment file is optional. Saved UI config takes precedence over environment variables.

Check:

```bash
systemctl status happy-life-dashboard happy-life-whatsapp happy-life-cloudflared
systemctl list-timers happy-life-google-sync.timer happy-life-recommendations.timer
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:21465/healthz
```

## 7. Pair WhatsApp

Do **not** expose port `21465` publicly. Use an SSH tunnel:

```bash
ssh -L 21465:127.0.0.1:21465 happy-life@YOUR_VPS
```

On your computer, open:

```text
http://127.0.0.1:21465/manager/
```

Create session `allianz`, scan the QR with the dedicated WhatsApp number, and wait for connected status.

## 8. Backfill old messages

After the session is connected, run a small batch first:

```bash
sudo -u happy-life bash -lc 'set -a; . /etc/happy-life/whatsapp.env; set +a; /opt/happy-life/.venv/bin/python /opt/happy-life/backfill_whatsapp.py --limit 10 --load-older'
```

If that works, run more prospects with a delay:

```bash
sudo -u happy-life bash -lc 'set -a; . /etc/happy-life/whatsapp.env; set +a; /opt/happy-life/.venv/bin/python /opt/happy-life/backfill_whatsapp.py --sleep 1'
```

History depth depends on what WhatsApp Web makes available. If it is incomplete, import WhatsApp chat exports separately.

## 9. Important limitations

- WPPConnect is unofficial. Use a dedicated number and accept account-restriction risk.
- Old WhatsApp history is limited to what the linked WhatsApp Web session can access. Test before relying on it.
- The dashboard never sends messages to prospects in this design.
- Do not expose WPPConnect port `21465`.
- Keep Cloudflare Access enabled for the dashboard hostname.
- Back up `whatsapp/tokens`, `whatsapp/userDataDir`, `data/crm.sqlite`, `data/followups.json`, `data/inferhub.json`, `config.google.json`, and Google credentials.
