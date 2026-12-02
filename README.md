# JARVIS — Mobile-to-PC AI Control

The active project in this repository is now a Windows PC remote-control web app. The previous native Android assistant source is preserved in `legacy-android/` for rollback/reference.

## Features
- Mobile responsive dark chat UI with Hindi/English typed commands and Web Speech API voice input.
- FastAPI + authenticated WebSocket.
- Gemini API function calling for app launch, screenshot, safe diagnostics and limited system controls.
- PIN/password authentication, 5 failed-login attempts per 5 minutes per client IP, expiring in-memory sessions.
- Screenshot displayed in the mobile browser.

## Security design
This app does not allow arbitrary shell execution. Terminal tool commands are exact allowlisted read-only diagnostics only: `whoami`, `hostname`, `ipconfig`, `ipconfig /all`, `tasklist`, `systeminfo`, `date`, `time`. Apps are allowlisted. Use a unique long password. Do not run as Administrator or expose via router port forwarding. Cloudflare Quick Tunnel makes the app public-reachable; use a strong password and Cloudflare Access/named tunnel for routine use. Only run on a PC you own or are authorized to control.

## Windows setup
Open PowerShell in repository root:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Set `PC_CONTROL_PIN` to a long unique password and `GEMINI_API_KEY` from https://aistudio.google.com/apikey. Keep `.env` private and never commit it.

Start the backend:

```powershell
python main.py
```

## Local Wi-Fi
Find the PC IPv4 address with `ipconfig`. On a phone connected to the same Wi-Fi, open `http://PC_IPV4:8000`. If needed, allow TCP 8000 only on Windows Private profile:

```powershell
New-NetFirewallRule -DisplayName "JARVIS PC Control LAN" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
```

Remove when no longer needed:

```powershell
Remove-NetFirewallRule -DisplayName "JARVIS PC Control LAN"
```

## Cloudflare Quick Tunnel
Install cloudflared from Cloudflare's official docs. Keep the backend running and open another PowerShell:

```powershell
cloudflared tunnel --url http://localhost:8000
```

Open the generated temporary `https://*.trycloudflare.com` URL on the phone, then authenticate. Stop with Ctrl+C. Quick Tunnel URL is temporary and changes. For persistent use, configure a named Tunnel and Cloudflare Access.

## Configuration
Copy `.env.example` to `.env` and configure:
- `PC_CONTROL_PIN`: required password (minimum 8 characters; use substantially longer).
- `GEMINI_API_KEY`: Google AI Studio key.
- `GEMINI_MODEL`: model id supported by your Gemini account.
- `PORT`: defaults to 8000.
- `SESSION_TTL_SECONDS`: default 12 hours.

## Tool allowlists
- `open_app`: Chrome, VS Code, Notepad, Calculator, Paint, File Explorer.
- `take_screenshot`: captures primary display and returns JPEG base64 to browser.
- `run_terminal_command`: exact read-only allowlist documented above.
- `system_control`: volume up/down, mute, media play/pause, Windows lock.

Add a known app executable path explicitly to `APP_PATHS`. Do not accept arbitrary executable paths or shell strings from the browser/model.

## Platform and testing
Backend requires Windows desktop access for pyautogui and the system controls. Voice recognition availability depends on the mobile browser. Verify on a real Windows PC and phone; CI compilation alone cannot verify desktop behavior. Screenshot data may include private information.
