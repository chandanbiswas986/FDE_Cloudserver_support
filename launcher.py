from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
STORAGE_DIR = PROJECT_ROOT / 'storage'
PID_FILE = STORAGE_DIR / 'app_server.pid'
LOG_FILE = STORAGE_DIR / 'app_server.log'
HOST = '127.0.0.1'
PORT = 8000
HEALTH_URL = f'http://{HOST}:{PORT}/health'
APP_URL = f'http://{HOST}:{PORT}/'


def port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def health_ok() -> bool:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=2) as response:
            return response.status == 200
    except Exception:
        return False


def load_pid() -> int | None:
    if not PID_FILE.exists():
        return None
    try:
        data = json.loads(PID_FILE.read_text(encoding='utf-8'))
        return int(data.get('pid')) if data.get('pid') else None
    except Exception:
        return None


def save_pid(pid: int) -> None:
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(json.dumps({'pid': pid, 'host': HOST, 'port': PORT}, indent=2), encoding='utf-8')


def process_running(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        if os.name == 'nt':
            output = subprocess.run(
                ['tasklist', '/FI', f'PID eq {pid}'],
                capture_output=True,
                text=True,
                check=False,
            )
            return str(pid) in output.stdout
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def start_server() -> int:
    try:
        import uvicorn  # noqa: F401
    except Exception as exc:
        raise SystemExit(
            'uvicorn is not installed for this Python environment.\n'
            'Run: python -m pip install -r requirements.txt'
        ) from exc

    python_exe = sys.executable
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    log_handle = LOG_FILE.open('a', encoding='utf-8')
    creationflags = 0
    kwargs = {}
    if os.name == 'nt':
        creationflags = subprocess.CREATE_NEW_CONSOLE
        kwargs['cwd'] = str(PROJECT_ROOT)
    process = subprocess.Popen(
        [python_exe, '-m', 'uvicorn', 'src.api:app', '--host', HOST, '--port', str(PORT)],
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        creationflags=creationflags,
        **kwargs,
    )
    save_pid(process.pid)
    return process.pid


def wait_until_ready(timeout_seconds: int = 25) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if health_ok():
            return True
        time.sleep(1)
    return False


def main() -> None:
    print('CloudServe Support Engine launcher')
    if health_ok():
        print('App is already running. Opening browser...')
        webbrowser.open(APP_URL)
        return

    pid = load_pid()
    if pid and process_running(pid):
        print(f'Existing app process found at PID {pid}. Waiting for health endpoint...')
        if wait_until_ready(10):
            webbrowser.open(APP_URL)
            return

    print('Starting app server...')
    pid = start_server()
    print(f'Started process PID {pid}. Waiting for app to become ready...')
    if wait_until_ready():
        print(f'App is ready at {APP_URL}')
        webbrowser.open(APP_URL)
        return

    print('Server process started but health endpoint did not become ready in time.')
    print(f'Check logs: {LOG_FILE}')
    print('You can also open the app manually later at:')
    print(APP_URL)


if __name__ == '__main__':
    main()
