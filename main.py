import os, re, time, hmac, base64, secrets, asyncio, shutil, subprocess
from pathlib import Path
from io import BytesIO
from typing import Any
from dotenv import load_dotenv
import pyautogui
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = types = None

load_dotenv()
ROOT = Path(__file__).resolve().parent
WEB = ROOT / "frontend"
PIN = os.getenv("PC_CONTROL_PIN", "")
API_KEY = os.getenv("GEMINI_API_KEY", "")
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
PORT = int(os.getenv("PORT", "8000"))
SESSION_TTL = int(os.getenv("SESSION_TTL_SECONDS", "43200"))
if len(PIN) < 8:
    raise RuntimeError("Set PC_CONTROL_PIN in .env (minimum 8 characters).")
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.15
app = FastAPI(title="JARVIS PC AI Control", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=WEB), name="static")
sessions: dict[str, float] = {}
attempts: dict[str, list[float]] = {}
latest_screen: str | None = None

APP_PATHS = {
    "chrome": [shutil.which("chrome"), os.path.expandvars(r"%ProgramFiles%\\Google\\Chrome\\Application\\chrome.exe"), os.path.expandvars(r"%ProgramFiles(x86)%\\Google\\Chrome\\Application\\chrome.exe"), os.path.expandvars(r"%LocalAppData%\\Google\\Chrome\\Application\\chrome.exe")],
    "vs code": [shutil.which("code"), os.path.expandvars(r"%LocalAppData%\\Programs\\Microsoft VS Code\\Code.exe"), os.path.expandvars(r"%ProgramFiles%\\Microsoft VS Code\\Code.exe")],
    "vscode": [shutil.which("code"), os.path.expandvars(r"%LocalAppData%\\Programs\\Microsoft VS Code\\Code.exe"), os.path.expandvars(r"%ProgramFiles%\\Microsoft VS Code\\Code.exe")],
    "notepad": [r"C:\\Windows\\System32\\notepad.exe"],
    "calculator": [r"C:\\Windows\\System32\\calc.exe"],
    "paint": [r"C:\\Windows\\System32\\mspaint.exe"],
    "file explorer": [r"C:\\Windows\\explorer.exe"],
}
SAFE_COMMANDS = {
    "whoami": ["whoami"], "hostname": ["hostname"], "ipconfig": ["ipconfig"],
    "ipconfig /all": ["ipconfig", "/all"], "tasklist": ["tasklist"],
    "systeminfo": ["systeminfo"], "date": ["cmd.exe", "/d", "/c", "date", "/t"],
    "time": ["cmd.exe", "/d", "/c", "time", "/t"],
}

def expire_sessions():
    now = time.time()
    for key, expiry in list(sessions.items()):
        if expiry <= now: sessions.pop(key, None)

def authenticate(token: str | None):
    expire_sessions()
    if not token or token not in sessions: raise HTTPException(401, "Authentication required")
    sessions[token] = time.time() + SESSION_TTL

class Login(BaseModel):
    pin: str = Field(min_length=1, max_length=128)

@app.get("/")
def index(): return FileResponse(WEB / "index.html")

@app.post("/api/login")
def login(body: Login, request: Request):
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    attempts[ip] = [t for t in attempts.get(ip, []) if now-t < 300]
    if len(attempts[ip]) >= 5: raise HTTPException(429, "Too many attempts. Wait 5 minutes.")
    if not hmac.compare_digest(body.pin, PIN):
        attempts[ip].append(now)
        raise HTTPException(401, "Incorrect password")
    attempts.pop(ip, None)
    token = secrets.token_urlsafe(32)
    sessions[token] = now + SESSION_TTL
    return {"token": token, "expires_in": SESSION_TTL}

def open_app(app_name: str) -> dict[str, Any]:
    name = app_name.strip().lower()
    paths = APP_PATHS.get(name)
    if not paths: return {"ok": False, "message": "App not allowlisted. Allowed: Chrome, VS Code, Notepad, Calculator, Paint, File Explorer."}
    for path in paths:
        if path and (Path(path).exists() or shutil.which(path)):
            try:
                subprocess.Popen([path], shell=False)
                return {"ok": True, "message": f"Opening {app_name}."}
            except Exception as exc: return {"ok": False, "message": str(exc)}
    return {"ok": False, "message": f"Could not find {app_name}; configure its executable path."}

def take_screenshot() -> dict[str, Any]:
    global latest_screen
    image = pyautogui.screenshot()
    image.thumbnail((1600, 1000))
    buf = BytesIO()
    image.save(buf, format="JPEG", quality=72, optimize=True)
    latest_screen = base64.b64encode(buf.getvalue()).decode("ascii")
    return {"ok": True, "message": "Desktop screenshot captured and ready for mobile preview."}

def run_terminal_command(command: str) -> dict[str, Any]:
    normalized = re.sub(r"\\s+", " ", command.strip().lower())
    argv = SAFE_COMMANDS.get(normalized)
    if not argv: return {"ok": False, "message": "Blocked. Allowed read-only commands: " + ", ".join(SAFE_COMMANDS)}
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=20, shell=False, cwd=str(Path.home()), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output = (result.stdout or "") + (result.stderr or "")
        return {"ok": result.returncode == 0, "exit_code": result.returncode, "output": output[:8000] or "(No output)"}
    except subprocess.TimeoutExpired: return {"ok": False, "message": "Command timed out."}
    except Exception as exc: return {"ok": False, "message": str(exc)}

def system_control(action: str) -> dict[str, Any]:
    value = action.strip().lower().replace("_", " ")
    try:
        if value in ("volume up", "volumeup"): pyautogui.press("volumeup", presses=3); return {"ok": True, "message": "Volume increased."}
        if value in ("volume down", "volumedown"): pyautogui.press("volumedown", presses=3); return {"ok": True, "message": "Volume decreased."}
        if value in ("mute", "volume mute"): pyautogui.press("volumemute"); return {"ok": True, "message": "Mute toggled."}
        if value in ("play pause", "media play pause"): pyautogui.press("playpause"); return {"ok": True, "message": "Media toggled."}
        if value in ("lock", "lock pc"):
            if os.name != "nt": return {"ok": False, "message": "PC lock is Windows-only."}
            subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"], shell=False)
            return {"ok": True, "message": "Windows lock requested."}
        return {"ok": False, "message": "Supported: volume up/down, mute, play pause, lock PC."}
    except Exception as exc: return {"ok": False, "message": str(exc)}

DECLARATIONS = [
    {"name":"open_app","description":"Open an allowlisted Windows desktop app. Valid names: Chrome, VS Code, Notepad, Calculator, Paint, File Explorer.","parameters":{"type":"OBJECT","properties":{"app_name":{"type":"STRING"}},"required":["app_name"]}},
    {"name":"take_screenshot","description":"Capture current desktop and return a screenshot to the mobile UI.","parameters":{"type":"OBJECT","properties":{},"required":[]}},
    {"name":"run_terminal_command","description":"Run only a safe read-only command from this exact allowlist: whoami, hostname, ipconfig, ipconfig /all, tasklist, systeminfo, date, time.","parameters":{"type":"OBJECT","properties":{"command":{"type":"STRING"}},"required":["command"]}},
    {"name":"system_control","description":"Supported actions: volume up, volume down, mute, play pause, lock PC.","parameters":{"type":"OBJECT","properties":{"action":{"type":"STRING"}},"required":["action"]}},
]
def run_tool(name, args):
    if name == "open_app": return open_app(str(args.get("app_name","")))
    if name == "take_screenshot": return take_screenshot()
    if name == "run_terminal_command": return run_terminal_command(str(args.get("command","")))
    if name == "system_control": return system_control(str(args.get("action","")))
    return {"ok":False,"message":"Unknown function."}

def ask_gemini(prompt: str):
    if not API_KEY or genai is None: return "Gemini isn't configured. Add GEMINI_API_KEY to .env and restart.", False
    client = genai.Client(api_key=API_KEY)
    declarations = [types.FunctionDeclaration(name=d["name"], description=d["description"], parameters=types.Schema.model_validate(d["parameters"])) for d in DECLARATIONS]
    config = types.GenerateContentConfig(
        system_instruction="You are JARVIS, a Windows PC assistant. Reply in Hindi/Hinglish if the user does. Call tools only for clear user instructions. Never claim success unless tool result says ok=true. Never bypass the allowlisted terminal commands. Ask for clarification for ambiguous requests.",
        tools=[types.Tool(function_declarations=declarations)], temperature=0.2)
    contents = [prompt]
    screenshot = False
    for _ in range(4):
        response = client.models.generate_content(model=MODEL, contents=contents, config=config)
        candidate = response.candidates[0].content
        contents.append(candidate)
        calls = [p.function_call for p in candidate.parts if getattr(p, "function_call", None)]
        if not calls: return (response.text or "Done."), screenshot
        parts = []
        for call in calls:
            result = run_tool(call.name, dict(call.args or {}))
            if call.name == "take_screenshot" and result.get("ok"): screenshot = True
            parts.append(types.Part.from_function_response(name=call.name, response=result))
        contents.append(types.Content(role="tool", parts=parts))
    return "Stopped after tool-call safety limit.", screenshot

@app.websocket("/ws")
async def websocket(websocket: WebSocket):
    token = websocket.query_params.get("token")
    try: authenticate(token)
    except HTTPException:
        await websocket.close(code=1008, reason="Authentication required")
        return
    await websocket.accept()
    try:
        await websocket.send_json({"type":"status","message":"Connected to your PC."})
        while True:
            data = await websocket.receive_json()
            if data.get("type") != "chat":
                await websocket.send_json({"type":"error","message":"Unsupported message."}); continue
            message = str(data.get("message","")).strip()
            if not message or len(message)>2000:
                await websocket.send_json({"type":"error","message":"Message length must be 1–2000 characters."}); continue
            reply, captured = await asyncio.to_thread(ask_gemini, message)
            await websocket.send_json({"type":"reply","message":reply})
            if captured and latest_screen:
                await websocket.send_json({"type":"screenshot","mime":"image/jpeg","data":latest_screen})
    except WebSocketDisconnect: pass
    except Exception:
        try: await websocket.send_json({"type":"error","message":"Server error. Reconnect and check backend terminal."})
        except Exception: pass

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")
