# Insurance Lead Scoring Dashboard

Interactive lead scoring dashboard for the Happy Life premium/contribution form responses.

The dashboard classifies prospects into **Hot**, **Warm**, and **Cold** using configurable premium thresholds, smoking status, medical history, contact validity, and form completeness.

## What was built

- Excel ETL with header-based sheet merging and timestamp deduplication.
- Optional direct Google Sheets connector via a read-only service account.
- In-dashboard Google Sheet connection modal for pasting a Sheet URL and choosing a worksheet.
- Robust Indonesian budget parser (`rb`, `jt`, ranges, annual values, malformed decimals).
- Phone normalization for domestic mobile, landline, and international numbers.
- Free-text medical history classification.
- Configurable lead scoring engine.
- Per-prospect follow-up tracking with quick actions, right-click menu, notes, filters, and server-side persistence.
- Read-only WPPConnect WhatsApp service scaffold for chat history and inbound message capture.
- Single-file offline dashboard: `dashboard.html`.
- Local HTTP server for Cloudflare Tunnel ingress: `serve.py`.
- CSV exports for audit and follow-up.
- Unit tests for parsing and scoring.

## Current default result

Current source: **Google Sheets → `Form Responses 4` only** (2026-01-19 → 2026-11-17).

With `warm_min = Rp 500.000`, `hot_min = Rp 1.000.000`, household risk, midpoint budget:

| Status | Count | % | Potential raw | Potential capped at Rp 20 jt |
|---|---:|---:|---:|---:|
| Hot | 80 | 13.7% | Rp 164.067.667 | Rp 164.067.667 |
| Warm | 240 | 41.0% | — | — |
| Cold | 266 | 45.4% | — | — |
| **Total** | **586** | **100%** | **Rp 451.595.934** | **Rp 451.595.934** |

Data quality snapshot:

- 25 responses without a usable budget.
- 5 invalid phone numbers.
- No budget outliers above Rp 20 juta/month in this tab.
- 1 response without a usable person name.
- 33 duplicate phone groups / 39 extra rows.
- 544 unique phone numbers.
- 586 responses from the `Form Responses 4` worksheet, synced on 2026-11-18.

The original Excel export contained four tabs and produced 1,567 responses. The current Google configuration intentionally reads only `Form Responses 4`. To switch to full history, set `worksheet` to `Form Responses 4, Form Responses 3, Form Responses 2, Form Responses 1` and rebuild.

These numbers change when thresholds or scoring options change.

## Project structure

```text
happy-life/
  build_dashboard.py          ETL, scoring, dashboard generator
  serve.py                    local HTTP server for Cloudflare Tunnel
  google_sheet_connect.py     dashboard Google Sheet connection tool
  message_store.py            SQLite WhatsApp message store
  wppconnect_webhook.py       inbound WPPConnect webhook parser
  wppconnect_client.py        read-only WPPConnect history client
  whatsapp_connection.py      WhatsApp status/session/QR proxy
  backfill_whatsapp.py        historical chat backfill job
  inferhub_client.py          InferHub OpenAI-compatible client
  inferhub_connect.py         InferHub key status/test/save
  recommendations.py          follow-up candidate scoring and drafting
  generate_recommendations.py daily recommendation JSON generator
  requirements-whatsapp.txt   Python WhatsApp client dependency
  config.json                 default thresholds and scoring options
  dashboard.html              generated self-contained dashboard
  requirements.txt
  requirements-google.txt     optional Google Sheets dependencies
  config.google.json.example  Google Sheets connector template
  web/
    index.template.html       dashboard shell
    styles.css
    app.js                    filters, charts, table, CSV export
  assets/
    chart.umd.min.js          vendored Chart.js
  data/
    dashboard_data.json       full embedded dataset
    summary.json              default KPI summary
    cleaned_responses.csv     one row per response
    persons.csv               one row per insured person
    flagged_responses.csv     rows with data-quality flags
    data_quality_report.csv   data-quality counts
    followups.json            runtime follow-up state (Git-ignored)
    crm.sqlite                runtime WhatsApp messages (Git-ignored)
    recommendations.json      daily recommendation list (Git-ignored)
  tests/
    test_scoring.py
    test_whatsapp.py
    test_recommendations.py
    test_google_connect.py
    test_connections.py
  scripts/
    build.ps1
    serve.ps1
    run.ps1
    tunnel.ps1
    setup-cloudflare.ps1
    sync-google.ps1
    sync-google-task.ps1
    watch-google.ps1
    connect-google.ps1
    install-google-sync-task.ps1
    install-cloudflared-service.ps1
    install-cloudflared-token-service.ps1
    install-dashboard-task.ps1
    install-autostart.ps1
    qa_dashboard.py
  cloudflared/
    config.example.yml
  whatsapp/
    package.json             WPPConnect Server CLI dependency
    package-lock.json
    .env.example
    start.sh                 Linux launcher using Node 22.22.2
    README.md
    tokens/                  runtime session data (Git-ignored)
    userDataDir/             runtime browser data (Git-ignored)
  deploy/
    README.md                VPS setup without Docker
    systemd/
      happy-life-dashboard.service
      happy-life-whatsapp.service
      happy-life-google-sync.service
      happy-life-google-sync.timer
      happy-life-recommendations.service
      happy-life-recommendations.timer
      happy-life-cloudflared.service
```

## Quick start

The dashboard is currently configured to read Google Sheets → `Form Responses 4`.

From `D:\KERJAAN\ONGOING\happy-life`:

```powershell
pip install -r requirements-google.txt
python build_dashboard.py --source google
python serve.py
```

Open <http://127.0.0.1:8000>.

After updating the code, restart `python serve.py` so the follow-up API (`/api/followups`) is available.

Refresh the Google source:

```powershell
.\scripts\sync-google.ps1
```

Serve only:

```powershell
.\scripts\serve.ps1
```

To rebuild from the Excel snapshot instead:

```powershell
python build_dashboard.py
```

`.\scripts\build.ps1` also builds from Excel.

Build and serve:

```powershell
.\scripts\run.ps1
```

## Customizing Hot / Warm / Cold

Use the left sidebar in the dashboard:

- **Warm minimum** — default Rp 500.000.
- **Hot minimum** — default Rp 1.000.000.
- Presets:
  - Conservative: 500k / 1,5 jt.
  - Balanced: 500k / 1 jt.
  - Aggressive: 300k / 750k.
- **Hot requires healthy / non-smoker** — default on.
- **Risk scope** — household (any insured person) or primary applicant only.
- **Budget mode** — midpoint, lower bound, or upper bound of a range.
- **Unique prospects only** — deduplicates by phone + name, keeping the latest submission.
- **Cap outlier budgets in potential** — default on, using `outlier_cap` (Rp 20 jt).
- **Reset to recommended** — restores `config.json` defaults.

The thresholds are saved in the browser's `localStorage`. KPI cards, charts, and the table recalculate instantly.

To change the defaults permanently, edit `config.json` and rebuild:

```json
{
  "warm_min": 500000,
  "hot_min": 1000000,
  "outlier_cap": 20000000,
  "risk_scope": "household",
  "budget_mode": "midpoint",
  "dedupe_phone": false,
  "hot_requires_healthy": true,
  "cap_outliers": true
}
```

## Scoring logic

Status is calculated as:

```text
IF name, valid phone, product, or budget is missing          -> Cold
ELSE IF budget >= hot_min
        AND health data is known
        AND no insured person smokes
        AND no insured person has medical history           -> Hot
ELSE IF budget >= warm_min                                  -> Warm
ELSE                                                        -> Cold
```

Notes:

- High budget but smoker/medical history → **Warm**.
- Medium budget → **Warm**.
- Missing health data → **Warm at best**, never Hot.
- Invalid phone or missing budget → **Cold**.
- The default thresholds are inclusive (`>=`).
- Potential is monthly. Multiply by 12 if an annual view is needed.

## Follow-up tracking

The dashboard tracks whether you have already handled a prospect.

### Mark a prospect

- Use the **Follow-up** dropdown in the table row.
- Or right-click the row for quick actions on desktop.
- Or tap **Actions** at the end of the row on phone/tablet.
- Or long-press the row on phone/tablet.
- Or tap the row to open **Detail**, then use the Follow-up section.

Statuses:

- Not followed up
- Contacted
- Followed up
- Not interested
- Closed

Followed-up rows get a green tint and a green dot next to the name.

On phone/iPad, the table scrolls horizontally. The **Actions** button is in the last column. The easiest touch path is to tap the row and use the Follow-up section in the detail drawer.

### Find handled prospects

- The **Followed up** KPI card shows handled vs remaining. Any status other than Not followed up counts as handled.
- The sidebar **Follow-up** filter narrows the table.
- The **Follow-up** column header sorts by status.
- CSV export includes `followup_status`, `followup_note`, and `followup_updated_at`.

### Persistence

- `serve.py` exposes `GET /api/followups` and `POST /api/followups`.
- Data is stored in `data/followups.json` with atomic writes and a thread lock.
- The browser keeps a `localStorage` mirror as a fallback when the server is unavailable or the dashboard is opened as a file.
- Each prospect has a stable follow-up key derived from timestamp + phone + name, so rebuilding the dashboard or adding new Google Form responses keeps the state attached.
- Multiple users share the same server file; the last write wins.
- Restart `python serve.py` once after updating the code so the follow-up API is loaded.

### Security and backup

- Follow-up notes may contain PII. Keep Cloudflare Access enabled.
- `data/followups.json` is Git-ignored.
- Back up `data/followups.json` if you need a separate follow-up history.
- If the dashboard shows “Saved locally. Server sync failed.”, the server is old or not reachable. Restart `serve.py` and retry.

## Connections modal

The top-bar **Connections** button has three tabs.

### Google Sheet

- Paste Sheet URL
- Check service-account access
- List worksheets
- Show/copy the service-account email
- Save the selected worksheet
- See last build status

### WhatsApp

- Show WPPConnect status
- Start the session
- Display the pairing QR in the dashboard
- Poll status until connected
- Disconnect or log out
- No send-message action

The dashboard server proxies these endpoints:

```text
GET  /api/whatsapp/status
POST /api/whatsapp/start
POST /api/whatsapp/close
POST /api/whatsapp/logout
```

The dashboard needs `WPPCONNECT_SECRET` from `/etc/happy-life/dashboard.env`. WPPConnect itself stays on `127.0.0.1:21465`.

### InferHub

- Show configured/not configured status
- Enter API key
- Set base URL and model
- Test the key with a small completion
- Save the configuration server-side
- Show only a masked key after saving

Stored at:

```text
data/inferhub.json
```

Git-ignored, with restrictive permissions on Linux. Environment variables remain supported; saved UI config takes precedence. The key is never returned to the browser after saving.

## Connect Google Forms responses

Google Forms stores responses in a Google Sheet. The dashboard can read that sheet directly with a Google service account, so you no longer need to download Excel manually.

The connector reads the sheet, runs the same ETL and scoring logic, writes `dashboard.html`, and updates the CSV/JSON outputs. The local server and Cloudflare Tunnel stay exactly the same.

### Current status on this machine

The service account has already been validated:

- Google Cloud project: `allianz-514203`
- Service account: `allianz@allianz-514203.iam.gserviceaccount.com`
- Key file: `credentials/google-service-account.json`
- Google token refresh: successful
- Google Sheets API: enabled (probe returned `SpreadsheetNotFound` for a dummy ID)
- Connected Google Sheet: yes
- Active worksheet: `Form Responses 4`
- Current responses: 586 (latest 2026-11-17)

### Connect from the dashboard

The dashboard has a **Google Sheet** button in the top bar.

1. Click **Connections → Google Sheet**.
2. Paste the Google Sheet URL.
3. Click **Check access**.
4. If access fails, copy the service-account email shown in the modal and share the Sheet with it as **Viewer**.
5. Choose the worksheet.
6. Click **Connect sheet**.

The tool writes `config.google.json`; the existing Google sync task rebuilds the dashboard within 2 minutes.

Users never handle the service-account JSON. The key stays on the server only. The tool can:

- extract the Sheet ID from a URL
- list worksheets
- validate service-account access
- save the chosen worksheet
- show the exact service-account email to share with

It cannot create a Google Cloud service account by itself; the administrator still creates the service account key once. Google Forms → **Link to Sheets** is also a Google Forms UI step because Forms does not expose a direct API to link responses to a spreadsheet.

If you need users to connect their own Google accounts without sharing with a service account, that requires an OAuth consent flow instead of a service account.

### 1. Prepare the Google Sheet

If the Form does not have a linked Sheet yet:

1. Open the Google Form.
2. Go to **Responses**.
3. Click **Link to Sheets** and choose **Create a new spreadsheet**.
4. Open the new spreadsheet.
5. Copy the full URL; you do not need to extract the ID manually.

The URL looks like:

```text
https://docs.google.com/spreadsheets/d/<SHEET_ID>/edit
```

The worksheet is usually named `Form Responses 1`. If it has a different name, list the worksheets later.

1. Open the Google Form.
2. Go to **Responses**.
3. Click the Google Sheets icon to create/open the linked response spreadsheet.
4. Open the spreadsheet and copy the Sheet ID from the URL:

```text
https://docs.google.com/spreadsheets/d/<SHEET_ID>/edit
```

The worksheet is usually named `Form Responses 1`. If it has a different name, list the worksheets later.

### 2. Create a Google service account

1. Open Google Cloud Console.
2. Create or select a project.
3. Go to **APIs & Services → Library**.
4. Enable **Google Sheets API**.
5. Go to **IAM & Admin → Service Accounts**.
6. Create a service account, for example `insurance-dashboard`.
7. Open the service account → **Keys → Add key → Create new key → JSON**.
8. Download the JSON file.
9. Copy the service account email, which looks like:

```text
insurance-dashboard@your-project.iam.gserviceaccount.com
```

### 3. Share the Google Sheet

In the response spreadsheet:

1. Click **Share**.
2. Add `allianz@allianz-514203.iam.gserviceaccount.com` (or your service account email).
3. Give it **Viewer** access.
4. Do not enable “Anyone with the link”.

The service account only needs read access.

### 4. Install dependencies

```powershell
pip install -r requirements-google.txt
```

### 5. Configure the connector

`config.google.json` has already been created on this machine with the credentials path and an empty `sheet_id`. Paste the Sheet URL into `sheet_id`:

```powershell
.\scripts\connect-google.ps1
```

The script prompts for the URL, writes `config.google.json`, and lists the worksheet names. Add `-Build` to build immediately:

```powershell
.\scripts\connect-google.ps1 -Build
```

For a fresh setup, copy the template:

```powershell
Copy-Item config.google.json.example config.google.json
```

Edit `config.google.json`:

```json
{
  "sheet_id": "1AbCdEfGhIjKlMnOpQrStUvWxYz",
  "worksheet": "Form Responses 1",
  "credentials_file": "credentials/google-service-account.json"
}
```

`sheet_id` accepts either the ID or the full Google Sheets URL; the connector extracts the ID automatically.

Place the downloaded service account JSON at:

```text
D:\KERJAAN\ONGOING\happy-life\credentials\google-service-account.json
```

`config.google.json` and `credentials/` are ignored by Git.

You can also use command-line flags instead of the config file:

```powershell
python build_dashboard.py --source google `
  --sheet-id "YOUR_SHEET_ID" `
  --worksheet "Form Responses 1" `
  --google-credentials "credentials\google-service-account.json"
```

Environment variables are supported as fallbacks:

- `GOOGLE_SHEET_ID`
- `GOOGLE_WORKSHEET`
- `GOOGLE_APPLICATION_CREDENTIALS`

### 6. List the worksheet names

```powershell
python build_dashboard.py --source google --list-worksheets
```

Expected output:

```text
Google Sheet worksheets:
  - Form Responses 1
```

If the title is different, put the exact title in `config.google.json` or pass `--worksheet`.

### 7. Build from Google Sheets

```powershell
python build_dashboard.py --source google
```

Then start or keep the server running:

```powershell
python serve.py
```

Open `http://127.0.0.1:8000` and click **Refresh data** after a sync. The dashboard does not auto-reload because that would reset the current filters.

If Google returns ambiguous slash dates, choose the date order:

```powershell
python build_dashboard.py --source google --date-order dmy
python build_dashboard.py --source google --date-order mdy
```

Google Sheets `UNFORMATTED_VALUE` serial dates are converted automatically, so `--date-order` mainly affects text timestamps.

### 8. Keep it in sync

The dashboard is a **static build**. It does not read Google Sheets directly in the browser. New rows appear only after `build_dashboard.py --source google` runs.

One-time sync:

```powershell
python build_dashboard.py --source google
```

Automatic sync (recommended):

```powershell
# PowerShell as Administrator
cd D:\KERJAAN\ONGOING\happy-life
.\scripts\install-google-sync-task.ps1
```

This registers the scheduled task **Allianz Google Sync**:

- Runs at startup
- Repeats every 2 minutes
- Runs as `SYSTEM`
- Writes `dashboard.html` and the CSV/JSON outputs
- Logs to `data\google-sync.log`

Check the log:

```powershell
Get-Content data\google-sync.log -Tail 30 -Encoding utf8
```

After a sync, click **Refresh data** in the dashboard. The page does not auto-reload because that would reset the current filters.

Option B — foreground watcher:

```powershell
.\scripts\watch-google.ps1 -IntervalSeconds 60
```

The watcher rebuilds the dashboard every minute and continues after errors. Keep it running in a terminal or run it through Task Scheduler/NSSM.

`install-autostart.ps1` now also installs the Google sync task. All options use `config.google.json` when no explicit flags are supplied.

### Near-real-time option

Google Forms does not provide a native webhook. Polling every 1–5 minutes is the simplest and most reliable setup. For near-real-time updates, add a Google Apps Script `onFormSubmit` trigger that calls a secured endpoint which runs `scripts\sync-google.ps1`; that requires an extra endpoint and secret. It is optional.

### Google connector troubleshooting

**`403 PERMISSION_DENIED`**

The sheet is not shared with the service account email, or the Google Sheets API is not enabled.

**`Worksheet not found`**

Run `python build_dashboard.py --source google --list-worksheets` and copy the exact title.

**`gspread` or `google-auth` missing**

```powershell
pip install -r requirements-google.txt
```

**Dates are wrong**

Use `--date-order dmy` for Indonesian dates or `--date-order mdy` for US-style dates. Serial date values are handled automatically.

**New responses do not appear**

The dashboard is static. Check the sync task and log:

```powershell
Get-ScheduledTask "Allianz Google Sync"
Get-Content data\google-sync.log -Tail 30 -Encoding utf8
```

Then click **Refresh data** in the dashboard. The credentials are valid if the log shows `Reading Google Sheet` and a `Responses:` count.

## Cloudflare Tunnel with your own domain

### Prerequisites

1. A domain whose DNS is managed by Cloudflare (nameservers changed to Cloudflare).
2. `cloudflared` installed. This machine already has `cloudflared 2026.7.1`.
3. The dashboard running locally on `127.0.0.1:8000`.

### 1. Start the dashboard locally

```powershell
python build_dashboard.py
python serve.py
```

Verify:

```powershell
Invoke-WebRequest http://127.0.0.1:8000/health
```

Expected: `{"status": "ok", "dashboard": true}`.

### 2. Authenticate cloudflared

```powershell
cloudflared tunnel login
```

A browser opens. Select the Cloudflare zone for your domain.

### Automated setup option

After `cloudflared login`, you can run the assistant:

```powershell
.\scripts\setup-cloudflare.ps1 -Hostname leads.yourdomain.com
```

It creates the tunnel, routes DNS, and writes `%USERPROFILE%\.cloudflared\config.yml` (with a backup if the file already exists). It does not configure Cloudflare Access, so complete the Access step below before sharing the URL.

### 3. Create the tunnel

```powershell
cloudflared tunnel create allianz-dashboard
cloudflared tunnel list
```

Copy the tunnel UUID from the output.

### 4. Route your domain

Example hostname: `leads.yourdomain.com`.

```powershell
cloudflared tunnel route dns allianz-dashboard leads.yourdomain.com
```

This creates the DNS record automatically. The hostname must be a subdomain of the zone selected during login.

### 5. Create the tunnel config

Copy `cloudflared/config.example.yml` to:

```text
%USERPROFILE%\.cloudflared\config.yml
```

Replace:

- `REPLACE_WITH_TUNNEL_UUID` with the tunnel UUID.
- `REPLACE_WITH_WINDOWS_USER` with your Windows user name.
- `leads.example.com` with your real hostname.

Example:

```yaml
tunnel: 12345678-abcd-1234-abcd-1234567890ab
credentials-file: C:/Users/admin/.cloudflared/12345678-abcd-1234-abcd-1234567890ab.json

ingress:
  - hostname: leads.yourdomain.com
    service: http://127.0.0.1:8000
  - service: http_status:404
```

### 6. Run the tunnel

```powershell
cloudflared tunnel run allianz-dashboard
```

Or:

```powershell
.\scripts\tunnel.ps1
```

Open `https://leads.yourdomain.com`.

### 7. Protect it with Cloudflare Access — required

This dashboard contains names, phone numbers, and medical history. Do not expose it publicly without access control.

1. Open Cloudflare Zero Trust.
2. Go to **Access → Applications**.
3. Click **Add an application → Self-hosted**.
4. Application name: `Insurance Lead Dashboard`.
5. Session duration: e.g. 8 hours.
6. Application domain: `leads.yourdomain.com`.
7. Add a policy:
   - Action: **Allow**.
   - Include: **Emails** or **Emails ending in**.
   - Add only the sales/management users who should see the data.
8. Choose an identity provider (One-time PIN is the quickest).
9. Save.

Test in an incognito window. You should be redirected to the Cloudflare Access login before seeing the dashboard.

Optional defense-in-depth: HTTP Basic Auth in `serve.py`:

```powershell
$env:DASHBOARD_USER = "admin"
$env:DASHBOARD_PASS = "use-a-long-random-password"
python serve.py
```

Basic Auth is not a replacement for Cloudflare Access.

### 8. Run both processes as Windows services

For production, the Python server and the tunnel must stay running.

Option A — Task Scheduler for the Python server:

- Program: `C:\Path\To\pythonw.exe`
- Arguments: `serve.py`
- Start in: `D:\KERJAAN\ONGOING\happy-life`
- Run whether the user is logged on or not.
- Trigger: At startup.

Option B — NSSM:

```powershell
nssm install InsuranceDashboard "C:\Path\To\python.exe" "serve.py"
nssm set InsuranceDashboard AppDirectory "D:\KERJAAN\ONGOING\happy-life"
nssm start InsuranceDashboard
```

For the tunnel, run as administrator:

```powershell
cloudflared service install
```

The service reads `%USERPROFILE%\.cloudflared\config.yml` and starts automatically. Check with:

```powershell
Get-Service cloudflared
```

If you prefer a remotely-managed tunnel from the Cloudflare dashboard, create the tunnel there, copy the connector token, and run:

```powershell
cloudflared service install <TOKEN>
```

Then add the public hostname `leads.yourdomain.com → http://127.0.0.1:8000` in the tunnel configuration.

### 9. Verify

```powershell
Invoke-WebRequest https://leads.yourdomain.com/health
```

Expected: `{"status": "ok", "dashboard": true}`.

If Cloudflare Access is enabled, an unauthenticated request is redirected to the access login.

## Run cloudflared in background and auto-start

### Current state of this computer

At the time of this check:

- `Cloudflared` service — Running, token-based, `LocalSystem`, Automatic.
- `cloudflared-glgm` service — Stopped, token-based, `LocalSystem`, Automatic.
- Allianz tunnel service — Running under the legacy name `-StopForeground`, token + local config, `LocalSystem`, Automatic.
- 2 cloudflared.exe processes are running.

The Allianz service name is a legacy name from an earlier installer bug. Rerunning the token installer creates `cloudflared-allianz` and removes `-StopForeground`.

### Install auto-start

Open PowerShell as Administrator:

```powershell
cd D:\KERJAAN\ONGOING\happy-life
```

#### Option A — token authentication + existing local ingress (recommended now)

```powershell
.\scripts\install-autostart.ps1 -TokenBased
```

This creates:

1. The scheduled task **Allianz Dashboard Server**:
   - Runs `pythonw.exe D:\KERJAAN\ONGOING\happy-life\serve.py` at startup.
   - Runs as `SYSTEM`, so it starts before login.
   - Restarts up to 3 times if it fails.

2. The Windows service **cloudflared-allianz**:
   - Runs as `LocalSystem`.
   - Starts automatically.
   - Uses token authentication plus the existing local ingress config:
   ```text
   cloudflared.exe tunnel --config C:\Users\admin\.cloudflared\config.yml run --token <TOKEN>
   ```
   - The installer obtains the token with `cloudflared tunnel token allianz-dashboard`; the token is not printed.
   - `il.prepress.my.id -> http://127.0.0.1:8000` stays in the local config.
   - If a legacy service named `-StopForeground` exists, it is removed.

3. The scheduled task **Allianz Google Sync**:
   - Runs at startup and every 2 minutes.
   - Runs `build_dashboard.py --source google`.
   - Logs to `data\google-sync.log`.

It also stops the manual `serve.py` process and manual Allianz tunnel to avoid duplicates.

#### Option B — pure token, like your other two services

This is the exact style of your existing `Cloudflared` and `cloudflared-glgm` services: token only, ingress configured in the Cloudflare dashboard.

1. In Cloudflare Zero Trust:
   - Go to **Networks → Tunnels → allianz-dashboard**.
   - Add a **Public Hostname**:
   ```text
   il.prepress.my.id -> http://127.0.0.1:8000
   ```
2. Install the service:

```powershell
.\scripts\install-autostart.ps1 -TokenBased -RemoteConfig
```

The service command is then:

```text
cloudflared.exe tunnel run --token <TOKEN>
```

If Cloudflare shows `allianz-dashboard` as a locally-managed tunnel and does not allow adding a public hostname, create a new remotely-managed tunnel in Zero Trust, add the public hostname, point DNS for `il.prepress.my.id` to the new tunnel, and use its token.

#### Option C — config only, no token

```powershell
.\scripts\install-autostart.ps1
```

This creates the service with:

```text
cloudflared.exe tunnel --config C:\Users\admin\.cloudflared\config.yml run allianz-dashboard
```

`cloudflared service install` is not used because its default service name would conflict with your existing `Cloudflared` service. The scripts create a uniquely named service instead.

### Run the steps separately

Token + local ingress:

```powershell
.\scripts\install-dashboard-task.ps1 -StopExisting
.\scripts\install-cloudflared-token-service.ps1 -StopForeground
```

Pure token with dashboard ingress:

```powershell
.\scripts\install-dashboard-task.ps1 -StopExisting
.\scripts\install-cloudflared-token-service.ps1 -RemoteConfig -StopForeground
```

Config only:

```powershell
.\scripts\install-dashboard-task.ps1 -StopExisting
.\scripts\install-cloudflared-service.ps1 -StopForeground
```

### Verify

```powershell
Get-Service cloudflared-allianz
Get-ScheduledTask "Allianz Dashboard Server"
Get-Process cloudflared
Invoke-WebRequest http://127.0.0.1:8000/health
cloudflared tunnel info allianz-dashboard
```

Expected:

- `cloudflared-allianz` is `Running`.
- The scheduled task exists and is `Ready`/`Running`.
- `Get-Process cloudflared` shows the running cloudflared services. `cloudflared-glgm` is currently stopped separately; start it only if you still need that tunnel.
- `/health` returns `{"status": "ok", "dashboard": true}`.
- `tunnel info` shows a connector for `allianz-dashboard`.

After a reboot, both start automatically.

### Background without auto-start

For a temporary hidden process:

```powershell
Start-Process "C:\Program Files (x86)\cloudflared\cloudflared.exe" `
  -ArgumentList "tunnel", "run", "allianz-dashboard" `
  -WindowStyle Hidden
```

This stops when you log off or reboot. Use the service for permanent background operation.

### Rollback

```powershell
Stop-Service cloudflared-allianz
sc.exe delete cloudflared-allianz
Unregister-ScheduledTask -TaskName "Allianz Dashboard Server" -Confirm:$false
```

Then run manually again:

```powershell
python serve.py
cloudflared tunnel run allianz-dashboard
```

### Notes

- The Allianz tunnel hostname is `il.prepress.my.id` → `http://127.0.0.1:8000`.
- `NT AUTHORITY\SYSTEM` has FullControl on `C:\Users\admin\.cloudflared`, so the LocalSystem service can read the config and credentials.
- Token-based services store the tunnel token in the Windows service configuration. `sc.exe qc cloudflared-allianz` will display it; do not share that output. Your two existing token services work the same way.
- If the config path or tunnel name changes, pass the parameters:

```powershell
.\scripts\install-cloudflared-token-service.ps1 -ConfigPath "..." -TunnelName "..."
```

- In `-RemoteConfig` mode, the public hostname must exist in Cloudflare Zero Trust. Without it, the connector runs but requests return 404.
- If Python moves, rerun the task script with `-PythonwPath "..."`.
- The installed cloudflared version is `2026.7.1`; `2026.10.7` is available. Upgrading is optional.
- The tunnel returns 502 if the dashboard server is not running, so keep the server task enabled.

## WhatsApp inbox (read-only)

The WPPConnect service captures WhatsApp messages for prospects. It is read-only: the dashboard does not call WPPConnect send endpoints.

Inbound flow:

```text
WPPConnect webhook
  → POST /api/whatsapp/webhook
  → data/crm.sqlite
  → GET /api/conversations
  → GET /api/conversations/{phone}
```

Backfill old history:

```powershell
python backfill_whatsapp.py --limit 10 --load-older
```

History depth depends on what the linked WhatsApp Web session exposes. If it is incomplete, import a WhatsApp chat export separately.

## Follow-up recommendations

Generate the daily list:

```powershell
python generate_recommendations.py
```

Optional InferHub drafting:

```text
INFERHUB_API_KEY=...
INFERHUB_BASE_URL=https://api.inferhub.dev/v1
INFERHUB_MODEL=alicn/deepseek-v4.1-flash-1017
```

The dashboard has a **Follow-up** tab with:

- recommendation cards
- priority and reason
- last message
- editable suggested message
- copy message
- conversation drawer
- mark followed up

No WhatsApp messages are sent from the dashboard. You copy the message and send it manually.

The systemd timer runs the recommendation job daily at 08:00 WIB:

```text
deploy/systemd/happy-life-recommendations.timer
```

## VPS deployment without Docker

The production deployment uses systemd, not Docker.

Files:

```text
deploy/README.md
deploy/systemd/happy-life-dashboard.service
deploy/systemd/happy-life-whatsapp.service
deploy/systemd/happy-life-google-sync.service
deploy/systemd/happy-life-google-sync.timer
deploy/systemd/happy-life-recommendations.service
deploy/systemd/happy-life-recommendations.timer
deploy/systemd/happy-life-cloudflared.service
```

Services:

| Unit | Purpose |
|---|---|
| `happy-life-dashboard` | Python dashboard on `127.0.0.1:8000` |
| `happy-life-whatsapp` | WPPConnect on `127.0.0.1:21465`, read-only usage |
| `happy-life-google-sync.timer` | Rebuilds from Google Sheets every 2 minutes |
| `happy-life-recommendations.timer` | Generates the daily follow-up list at 08:00 WIB |
| `happy-life-cloudflared` | Exposes only the dashboard through Cloudflare Tunnel |

WPPConnect is **not** exposed publicly. Pair WhatsApp through an SSH tunnel to the Manager UI:

```bash
ssh -L 21465:127.0.0.1:21465 happy-life@YOUR_VPS
```

Then open:

```text
http://127.0.0.1:21465/manager/
```

The WhatsApp service is read-only in this design. The dashboard does not call WPPConnect send endpoints.

See `deploy/README.md` for the full VPS setup, Node 22.22.2, Chromium, secrets, and systemd installation.

## Security notes

- The dashboard contains PII and medical information. Treat it as confidential.
- Keep `serve.py` bound to `127.0.0.1`; do not expose port 8000 directly.
- Use Cloudflare Access for every production hostname.
- Do not put the tunnel token, credentials JSON, or Basic Auth password in source control.
- The generated `dashboard.html` embeds the full dataset. Do not place it on a public static host.
- `noindex` is set, but that is not access control.
- Restrict Cloudflare Access to a small email list and review it periodically.
- Consider enabling Cloudflare WAF and rate limiting on the hostname.

## Refresh workflow

When the Excel export changes:

```powershell
python build_dashboard.py --input "new-export.xlsx"
```

Then reload the browser. The tunnel and server do not need to restart.

Useful flags:

```powershell
python build_dashboard.py --warm-min 500000 --hot-min 1000000
python build_dashboard.py --outlier-cap 20000000
```

## Tests

```powershell
python -m unittest discover -s tests -v
```

Current coverage: 52 unit tests for money parsing, phone normalization/validity, health classification, occupation mapping, date parsing, Google Sheets adapter behavior, sheet URL parsing, stable follow-up keys, follow-up API validation/storage, WhatsApp parsing/storage, WhatsApp connection status, InferHub connection storage, recommendations, Google Sheet connection, and scoring thresholds.

Browser-level QA (requires Playwright and Chrome/Edge; the script uses the installed browser, so `playwright install` is not required):

```powershell
pip install playwright
python scripts\qa_dashboard.py
```

The QA script verifies the default KPIs, all six chart canvases, status filtering, live threshold recalculation against the Python scoring engine, reset behavior, the prospect drawer, unique-prospect deduplication, and the browser console for errors.

## Data processing notes

- Current Google source: `Form Responses 4` only (586 responses).
- The original Excel export had four tabs; the full-history Excel build produced 1,567 responses.
- Google Sheets repeats column headers for each insured-person block. The connector numbers duplicates automatically (`Nama Lengkap`, `Nama Lengkap 2`, …), matching the Excel layout.
- FR4 has a different column order, so columns are mapped by header name.
- The form stores up to six insured persons per response. Duplicate names inside one response are merged, and their budgets are summed once.
- In the current FR4 source, 544 responses contain one insured person and 42 contain multiple. 174 store the applicant in a family-member slot instead of the main slot; 1 row has no usable name. The primary applicant is the main slot if present, otherwise the oldest insured person.
- Budget ranges use the midpoint by default; low/high bounds are stored and selectable.
- Annual budgets are divided by 12.
- Budget outliers above Rp 20 juta are flagged and capped in the potential KPI by default.
- Medical history is free text. The classifier uses a condition keyword list plus explicit healthy phrases; unrecognized text is treated conservatively as medical history. Unknown health data never becomes Hot.
- Phone numbers are normalized for mobile, landline, and international formats. Invalid or missing numbers make the lead Cold.
- “Family” is a coverage type (`Asuransi = Keluarga`), not a product type. The dashboard shows product and coverage separately.

## Troubleshooting

**`dashboard.html` is missing**

Run `python build_dashboard.py --source google` for the current Google setup, or `python build_dashboard.py` for the Excel snapshot.

**Server returns 503**

The server is running but `dashboard.html` has not been generated. Build first.

**Follow-up says “Saved locally. Server sync failed.”**

Restart `python serve.py`. An older server process does not expose `/api/followups`. Verify:

```powershell
Invoke-WebRequest http://127.0.0.1:8000/api/followups
```

It should return `{}` or a JSON map, not 404.

**Cloudflare shows 502 / 1033**

`cloudflared` cannot reach `http://127.0.0.1:8000`. Confirm `serve.py` is running and `curl http://127.0.0.1:8000/health` works.

**DNS does not resolve**

Confirm the domain is active on Cloudflare and run `cloudflared tunnel route dns` again.

**Access login loops**

Check the Access application domain exactly matches the hostname, and that the policy includes your email.

**Charts are empty**

Open the browser console. Confirm `dashboard.html` was generated completely (it should be around 2 MB and include Chart.js inline).