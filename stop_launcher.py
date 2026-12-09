from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
PID_FILE = PROJECT_ROOT / 'storage' / 'app_server.pid'


def load_pid() -> int | None:
    if not PID_FILE.exists():
        return None
    try:
        return int(json.loads(PID_FILE.read_text(encoding='utf-8')).get('pid'))
    except Exception:
        return None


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


def stop_process(pid: int) -> None:
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], check=False)
    else:
        os.kill(pid, signal.SIGTERM)


def main() -> None:
    pid = load_pid()
    if not pid:
        print('No stored app PID found.')
        return
    if not process_running(pid):
        print(f'Process {pid} is not running. Removing stale PID file.')
        PID_FILE.unlink(missing_ok=True)
        return
    print(f'Stopping CloudServe app process {pid}...')
    stop_process(pid)
    time.sleep(1)
    if not process_running(pid):
        print('App stopped successfully.')
        PID_FILE.unlink(missing_ok=True)
    else:
        print('App may still be running. Check Task Manager.')


if __name__ == '__main__':
    main()
