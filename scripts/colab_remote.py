#!/usr/bin/env python3
"""Direct Termux -> Google Colab runtime client (REST + Jupyter WebSocket).

No Colab CLI, shell wrapper, or notebook URL is used.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import quote, urlparse

import requests
import websocket
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow

API = "https://colaboratory.googleapis.com/v1beta"
SCOPE = "https://www.googleapis.com/auth/colaboratory"
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "google-colab-manager"
CLIENT_FILE = Path(os.environ.get("GCM_OAUTH_CLIENT_FILE", CONFIG_DIR / "client_secret.json"))
TOKEN_FILE = Path(os.environ.get("GCM_OAUTH_TOKEN_FILE", CONFIG_DIR / "token.json"))
TIMEOUT = 45


def say(message: str) -> None:
    print(message, flush=True)


def private_file(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass


def credentials():
    from google.oauth2.credentials import Credentials

    private_file(TOKEN_FILE)
    creds = None
    if TOKEN_FILE.is_file():
        try:
            creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), [SCOPE])
        except Exception:
            TOKEN_FILE.rename(TOKEN_FILE.with_suffix(".invalid"))
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        try:
            TOKEN_FILE.chmod(0o600)
        except OSError:
            pass
    if not creds or not creds.valid:
        if not CLIENT_FILE.is_file():
            raise RuntimeError(
                f"OAuth Desktop client JSON belum ada: {CLIENT_FILE}\n"
                "Buat OAuth Client ID bertipe Desktop app di Google Cloud Console, "
                "download JSON, lalu simpan sebagai file tersebut. "
                "Atau set GCM_OAUTH_CLIENT_FILE ke lokasi JSON."
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), [SCOPE])
        say("[AUTH] Browser akan dibuka satu kali untuk persetujuan Google.")
        creds = flow.run_local_server(
            host="127.0.0.1", port=0, open_browser=True,
            authorization_prompt_message="Buka URL ini jika browser tidak terbuka: {url}",
            success_message="Login berhasil. Anda dapat menutup halaman ini dan kembali ke Termux.",
            access_type="offline", prompt="consent",
        )
    private_file(TOKEN_FILE)
    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    try:
        TOKEN_FILE.chmod(0o600)
    except OSError:
        pass
    return creds


def api_request(method: str, path: str, **kwargs):
    creds = credentials()
    creds.refresh(Request()) if creds.expired and creds.refresh_token else None
    headers = dict(kwargs.pop("headers", {}))
    headers["Authorization"] = f"Bearer {creds.token}"
    response = requests.request(method, API + path, headers=headers, timeout=TIMEOUT, **kwargs)
    if response.status_code == 401:
        creds.refresh(Request())
        headers["Authorization"] = f"Bearer {creds.token}"
        response = requests.request(method, API + path, headers=headers, timeout=TIMEOUT, **kwargs)
    if not response.ok:
        raise RuntimeError(f"Colab API {response.status_code}: {response.text[:1500]}")
    return response.json() if response.content else {}


def runtime_list():
    result = api_request("GET", "/runtimes")
    runtimes = result.get("runtimes", [])
    if not runtimes:
        say("Tidak ada runtime aktif.")
        return
    for item in runtimes:
        say(f"{item.get('name','?')}  state={item.get('state','?')}  "
            f"machine={item.get('machineConfig',{}).get('machineType','?')}")


def runtime_get(name: str):
    return api_request("GET", "/" + quote(name, safe="/"))


def active_runtime(name: str | None = None):
    if name:
        return runtime_get(name)
    items = api_request("GET", "/runtimes").get("runtimes", [])
    if not items:
        raise RuntimeError("Belum ada runtime aktif. Buat runtime terlebih dahulu di aplikasi Colab.")
    return items[0]


def connection(runtime: dict):
    name = runtime.get("name")
    if not name:
        raise RuntimeError("Respons runtime tidak berisi resource name.")
    # connectionInfo is output-only and its proxy token is short-lived.
    fresh = runtime_get(name)
    info = fresh.get("connectionInfo") or {}
    base = info.get("url")
    token = info.get("token")
    if not base or not token:
        raise RuntimeError("Runtime belum siap atau connectionInfo belum tersedia.")
    return base.rstrip("/"), token


def execute(source: str, runtime_name: str | None = None):
    runtime = active_runtime(runtime_name)
    base, token = connection(runtime)
    headers = {"Authorization": f"token {token}", "X-Colab-Runtime-Proxy-Token": token}
    session = uuid.uuid4().hex
    response = requests.post(base + "/api/kernels", headers=headers, json={}, timeout=TIMEOUT)
    if not response.ok:
        raise RuntimeError(f"Gagal membuat Jupyter kernel ({response.status_code}): {response.text[:1000]}")
    kernel = response.json()["id"]
    parsed = urlparse(base)
    ws_scheme = "wss" if parsed.scheme == "https" else "ws"
    ws_url = f"{ws_scheme}://{parsed.netloc}{parsed.path.rstrip('/')}/api/kernels/{kernel}/channels?session_id={session}"
    ws = None
    try:
        ws = websocket.create_connection(
            ws_url, header=[f"Authorization: token {token}",
                            f"X-Colab-Runtime-Proxy-Token: {token}"],
            timeout=TIMEOUT, origin=base,
        )
        msg_id = uuid.uuid4().hex
        message = {
            "header": {"msg_id": msg_id, "username": "termux", "session": session,
                       "msg_type": "execute_request", "version": "5.3"},
            "parent_header": {}, "metadata": {},
            "content": {"code": source, "silent": False, "store_history": False,
                        "user_expressions": {}, "allow_stdin": True, "stop_on_error": True},
            "channel": "shell", "buffers": [],
        }
        ws.send(json.dumps(message))
        last_activity = time.monotonic()
        idle = False
        while time.monotonic() - last_activity < 900:
            try:
                raw = ws.recv()
            except websocket.WebSocketTimeoutException:
                if idle:
                    break
                continue
            if not raw:
                continue
            last_activity = time.monotonic()
            packet = json.loads(raw)
            parent = packet.get("parent_header", {})
            if parent.get("msg_id") != msg_id:
                continue
            kind = packet.get("msg_type") or packet.get("header", {}).get("msg_type")
            content = packet.get("content", {})
            if kind == "stream":
                sys.stdout.write(content.get("text", ""))
                sys.stdout.flush()
            elif kind in ("display_data", "execute_result"):
                data = content.get("data", {})
                text = data.get("text/plain")
                if text:
                    say(text)
            elif kind == "error":
                say("\n[REMOTE ERROR] " + "\n".join(content.get("traceback", [])))
            elif kind == "input_request":
                prompt = content.get("prompt", "")
                if prompt:
                    say(prompt)
                try:
                    answer = input()
                except EOFError:
                    answer = ""
                reply = {
                    "header": {"msg_id": uuid.uuid4().hex, "username": "termux",
                               "session": session, "msg_type": "input_reply", "version": "5.3"},
                    "parent_header": packet.get("header", {}), "metadata": {},
                    "content": {"value": answer}, "channel": "stdin", "buffers": [],
                }
                ws.send(json.dumps(reply))
            elif kind == "status" and content.get("execution_state") == "idle":
                idle = True
                break
        if not idle:
            raise RuntimeError("Timeout menunggu eksekusi kernel Colab.")
    finally:
        if ws:
            ws.close()
        try:
            requests.delete(base + f"/api/kernels/{kernel}", headers=headers, timeout=15)
        except requests.RequestException:
            pass


def remote_mount(runtime_name: str | None):
    execute(
        "from google.colab import drive\n"
        "import os\n"
        "p='/content/drive/MyDrive'\n"
        "if os.path.isdir(p): print('[OK] Google Drive sudah ter-mount:', p)\n"
        "else: drive.mount('/content/drive')\n",
        runtime_name,
    )


def remote_build(mode: str, runtime_name: str | None):
    repo = "https://github.com/bulanramadhan/google-colab-mobile.git"
    code = f"""
import os, subprocess
root='/content/google-colab-mobile'
if not os.path.isdir(root+'/.git'):
    subprocess.run(['git','clone','--branch','feature/android-app-foundation','{repo}',root],check=True)
else:
    subprocess.run(['git','-C',root,'fetch','origin'],check=True)
    subprocess.run(['git','-C',root,'checkout','feature/android-app-foundation'],check=True)
    subprocess.run(['git','-C',root,'pull','--ff-only','origin','feature/android-app-foundation'],check=True)
os.chdir(root)
subprocess.run(['python3','scripts/setup_colab_android.py'],check=True)
subprocess.run(['python3','scripts/build_android.py','{mode}'],check=True)
"""
    execute(code, runtime_name)


def main():
    parser = argparse.ArgumentParser(description="Jalankan tugas Colab langsung dari Termux dengan Python.")
    parser.add_argument("--runtime", help="Resource name runtime Colab (opsional).")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("login", help="Login Google satu kali dan simpan refresh token.")
    sub.add_parser("status", help="Daftar runtime aktif.")
    runp = sub.add_parser("run", help="Jalankan file Python lokal pada runtime Colab.")
    runp.add_argument("file")
    runp = sub.add_parser("exec", help="Jalankan satu baris/blok kode Python di runtime Colab.")
    runp.add_argument("code")
    sub.add_parser("mount-drive", help="Mount Google Drive pada runtime.")
    buildp = sub.add_parser("build", help="Clone/update repo dan build APK di Colab.")
    buildp.add_argument("mode", choices=["debug", "release"], nargs="?", default="debug")
    args = parser.parse_args()

    if args.command == "login":
        credentials()
        say("[OK] Login tersimpan dengan izin file privat.")
    elif args.command == "status":
        runtime_list()
    elif args.command == "run":
        path = Path(args.file).expanduser()
        if not path.is_file():
            raise RuntimeError(f"File tidak ditemukan: {path}")
        execute(path.read_text(encoding="utf-8"), args.runtime)
    elif args.command == "exec":
        execute(args.code, args.runtime)
    elif args.command == "mount-drive":
        remote_mount(args.runtime)
    elif args.command == "build":
        remote_build(args.mode, args.runtime)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130)
    except Exception as exc:
        say(f"[ERROR] {exc}")
        raise SystemExit(1)
