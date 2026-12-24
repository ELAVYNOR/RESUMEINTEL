#!/usr/bin/env python3
"""resumeai: start the ResumeAI backend and frontend with one command.

    resumeai start      run backend + frontend, open the browser
    resumeai setup      one-time install of Python and Node dependencies
    resumeai status     show whether the servers are running
    resumeai stop       stop servers started with `resumeai start --background`

Place this file in the project root (next to `backend/` and `frontend/`),
then run `pip install -e .` once to get the `resumeai` command everywhere.
"""

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
import urllib.request
from pathlib import Path

IS_WINDOWS = os.name == "nt"
ROOT = Path(os.environ.get("RESUMEAI_HOME") or Path(__file__).resolve().parent)
FRONTEND = ROOT / "frontend"
STATE_FILE = ROOT / ".resumeai.pids.json"

SEED_FILES = {
    "data/personal/profile.json": "{}",
    "data/personal/contact.json": "{}",
    "data/personal/skills.json": "{}",
    "data/personal/summary.json": '{"summary": ""}',
    "data/personal/education.json": "[]",
    "data/personal/experience.json": "[]",
    "data/personal/certifications.json": "[]",
    "data/personal/achievements.json": "[]",
    "data/projects/projects.json": "[]",
}


# ------------------------------------------------------------------ helpers
def say(msg: str) -> None:
    print(f"[resumeai] {msg}", flush=True)


def fail(msg: str) -> "None":
    print(f"[resumeai] ERROR: {msg}", file=sys.stderr, flush=True)
    sys.exit(1)


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
        return s.connect_ex(("127.0.0.1", port)) != 0


def wait_for_port(port: int, timeout: float) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if not port_free(port):
            return True
        time.sleep(0.4)
    return False


def check_project() -> None:
    if not (ROOT / "backend" / "main.py").exists():
        fail(f"backend/main.py not found in {ROOT}. Put resumeai.py in the project "
             "root, or set RESUMEAI_HOME to the project folder.")
    if not (FRONTEND / "package.json").exists():
        fail(f"frontend/package.json not found in {ROOT}. Put the frontend folder "
             "inside the project root.")


def npm_cmd() -> str:
    path = shutil.which("npm.cmd" if IS_WINDOWS else "npm")
    if not path:
        fail("npm not found. Install Node.js from https://nodejs.org and try again.")
    return path


def seed_data() -> None:
    """Create empty data files on first run (same as docker-entrypoint.sh)."""
    for sub in ("generated/html", "generated/pdf", "generated/css",
                "generated/assets", "data/personal", "data/projects", "assets"):
        (ROOT / sub).mkdir(parents=True, exist_ok=True)
    for rel, content in SEED_FILES.items():
        path = ROOT / rel
        if not path.exists():
            path.write_text(content + "\n", encoding="utf-8")


def backend_deps_ok() -> bool:
    probe = "import uvicorn, fastapi, chromadb, pypdfium2; from google import genai; import backend.main"
    return subprocess.run([sys.executable, "-c", probe],
                          cwd=ROOT).returncode == 0


def spawn(cmd, cwd, env=None) -> subprocess.Popen:
    kwargs = {}
    if IS_WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(
        cmd, cwd=str(cwd), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1, **kwargs,
    )


def pump(proc: subprocess.Popen, label: str) -> None:
    for line in proc.stdout:  # type: ignore[union-attr]
        print(f"[{label}] {line.rstrip()}", flush=True)


def kill_tree(pid: int) -> None:
    try:
        if IS_WINDOWS:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True)
        else:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def pid_alive(pid: int) -> bool:
    try:
        if IS_WINDOWS:
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"],
                                 capture_output=True, text=True).stdout
            return str(pid) in out
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return {}


# ----------------------------------------------------------------- commands
def cmd_setup(_args) -> None:
    check_project()
    say("Installing Python packages...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-r",
                           str(ROOT / "requirements.txt")], cwd=ROOT)
    say("Installing Chromium for PDF generation...")
    subprocess.check_call([sys.executable, "-m", "playwright", "install", "chromium"],
                          cwd=ROOT)
    say("Installing frontend packages...")
    subprocess.check_call([npm_cmd(), "install"], cwd=FRONTEND)
    seed_data()
    if not (ROOT / ".env").exists() and (ROOT / ".env.example").exists():
        shutil.copy(ROOT / ".env.example", ROOT / ".env")
        say("Created .env from .env.example. Open it and add your API keys.")
    say("Setup done. Run: resumeai start")


def cmd_start(args) -> None:
    check_project()
    if STATE_FILE.exists() and any(pid_alive(p) for p in load_state().values()):
        fail("ResumeAI is already running (background). Run `resumeai stop` first.")
    if not backend_deps_ok():
        fail("Python packages missing. Run `resumeai setup` once first.")
    if not (FRONTEND / "node_modules").exists():
        fail("Frontend packages missing. Run `resumeai setup` once first.")
    if not (ROOT / ".env").exists():
        say("Warning: no .env file found. AI keys and sign-in settings will be missing.")
    for name, port in (("backend", args.backend_port), ("frontend", args.port)):
        if not port_free(port):
            fail(f"Port {port} ({name}) is already in use. Use "
                 f"--{'backend-port' if name == 'backend' else 'port'} to pick another.")

    seed_data()
    backend_cmd = [sys.executable, "-m", "uvicorn", "backend.main:app",
                   "--host", "127.0.0.1", "--port", str(args.backend_port)]
    if not args.no_reload:
        backend_cmd.append("--reload")
    frontend_env = {**os.environ,
                    "VITE_BACKEND_URL": f"http://127.0.0.1:{args.backend_port}"}
    frontend_cmd = [npm_cmd(), "run", "dev", "--", "--port", str(args.port),
                    "--strictPort", "--host", "127.0.0.1"]

    say("Starting backend...")
    backend = spawn(backend_cmd, ROOT)
    say("Starting frontend...")
    frontend = spawn(frontend_cmd, FRONTEND, frontend_env)
    procs = {"backend": backend, "frontend": frontend}
    for label, proc in procs.items():
        threading.Thread(target=pump, args=(proc, label), daemon=True).start()

    STATE_FILE.write_text(json.dumps({k: p.pid for k, p in procs.items()}))
    url = f"http://localhost:{args.port}"

    def stop_all(*_):
        say("Stopping...")
        for p in procs.values():
            kill_tree(p.pid)
        STATE_FILE.unlink(missing_ok=True)

    try:
        deadline = time.monotonic() + 60
        ready = False
        while time.monotonic() < deadline and all(p.poll() is None for p in procs.values()):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{args.backend_port}/", timeout=1) as response:
                    ready = json.load(response).get("status") == "running"
                if ready and not port_free(args.port):
                    break
            except (OSError, ValueError):
                pass
            time.sleep(0.4)
        else:
            stop_all()
            fail("Servers did not start in time. Check the log lines above.")
    except KeyboardInterrupt:
        stop_all()
        return
    say(f"Ready: {url}   (backend on port {args.backend_port})")
    if not args.no_browser:
        webbrowser.open(url)

    if args.background:
        say("Running in background. Stop with: resumeai stop")
        return

    say("Press Ctrl+C to stop both servers.")
    try:
        while all(p.poll() is None for p in procs.values()):
            time.sleep(0.5)
        dead = [k for k, p in procs.items() if p.poll() is not None]
        say(f"{', '.join(dead)} exited unexpectedly.")
    except KeyboardInterrupt:
        pass
    finally:
        stop_all()


def cmd_stop(_args) -> None:
    state = load_state()
    if not state:
        say("Nothing to stop (no background session found).")
        return
    for name, pid in state.items():
        kill_tree(pid)
        say(f"Stopped {name} (pid {pid}).")
    STATE_FILE.unlink(missing_ok=True)


def cmd_status(args) -> None:
    for name, port in (("backend", args.backend_port), ("frontend", args.port)):
        up = not port_free(port)
        say(f"{name:9} port {port}: {'RUNNING' if up else 'stopped'}")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="resumeai", description="Run the ResumeAI backend and frontend.")
    sub = parser.add_subparsers(dest="command", required=True)

    def ports(p):
        p.add_argument("--port", type=int, default=5173, help="frontend port (5173)")
        p.add_argument("--backend-port", type=int, default=8000,
                       help="backend port (8000)")

    p_start = sub.add_parser("start", help="start backend + frontend")
    ports(p_start)
    p_start.add_argument("--no-browser", action="store_true",
                         help="do not open the browser")
    p_start.add_argument("--no-reload", action="store_true",
                         help="disable backend auto-reload")
    p_start.add_argument("-b", "--background", action="store_true",
                         help="return to the terminal; stop later with `resumeai stop`")
    p_start.set_defaults(func=cmd_start)

    p_stop = sub.add_parser("stop", help="stop background servers")
    p_stop.set_defaults(func=cmd_stop)

    p_status = sub.add_parser("status", help="show server status")
    ports(p_status)
    p_status.set_defaults(func=cmd_status)

    p_setup = sub.add_parser("setup", help="install dependencies (run once)")
    p_setup.set_defaults(func=cmd_setup)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
