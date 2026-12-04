"""Cloud-Reaper desktop launcher.

Starts the Go performance engine (``bin/reaper-engine --mode unified``) as a
resident subprocess and then serves the FastAPI/Socket.IO dashboard with
uvicorn on port 5001.

Both processes run with the install root as their working directory so they
share ``<root>/data/reaper.db`` and the Go bridge is reachable on :7070.

This module is the PyInstaller entry point for the packaged Windows build,
but it also works when run from a source checkout (``python packaging/reaper_launcher.py``)
provided dependencies are installed and ``bin/reaper-engine.exe`` has been built.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path


def install_root() -> Path:
    """Return the application root (install dir when frozen, repo root otherwise)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def _engine_binary(root: Path) -> Path | None:
    name = "reaper-engine.exe" if os.name == "nt" else "reaper-engine"
    for candidate in (root / "bin" / name, root / "src" / "engine-go" / name):
        if candidate.is_file():
            return candidate
    return None


def main() -> int:
    root = install_root()
    # Resolve .env, docs/, data/ etc. relative to the install root regardless
    # of the caller's working directory (desktop shortcuts, CLI, tests).
    os.chdir(root)

    # Load <root>/.env into os.environ BEFORE spawning the Go engine so both
    # runtimes see the same credentials (the Go subprocess does not read .env
    # itself, and app_async's own load_dotenv() won't override these values).
    env_file = root / ".env"
    if env_file.is_file():
        try:
            from dotenv import load_dotenv

            load_dotenv(env_file)
        except ImportError:
            pass

    go_port = os.getenv("REAPER_GO_BRIDGE_PORT", "7070")
    host = os.getenv("FLASK_HOST", "127.0.0.1")
    web_port = int(os.getenv("FLASK_PORT", "5001"))
    dashboard_url = f"http://{host}:{web_port}"

    # Ensure both runtimes agree on the SQLite location even if cwd differs.
    # setdefault keeps an explicit DATABASE_URL (env or .env) authoritative.
    db_file = (root / "data" / "reaper.db").resolve().as_posix()
    os.environ.setdefault("DATABASE_URL", f"sqlite:///{db_file}")
    (root / "data").mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()

    engine_proc: subprocess.Popen | None = None
    engine = _engine_binary(root)
    if engine is not None:
        print(f"[*] Starting Go engine: {engine} --mode unified --port {go_port}")
        try:
            engine_proc = subprocess.Popen(
                [str(engine), "--mode", "unified", "--port", go_port],
                cwd=str(root),
                env=env,
            )
        except OSError as exc:
            print(f"[!] Could not start Go engine ({exc}) — Python layer only")
            engine_proc = None
    else:
        print("[!] Go engine binary not found — running Python layer only")

    def _open_browser() -> None:
        time.sleep(4)
        webbrowser.open(dashboard_url)

    threading.Thread(target=_open_browser, daemon=True).start()

    try:
        import uvicorn

        print(f"\n[+] Cloud-Reaper Dashboard Active at {dashboard_url}")
        print("[*] Engine: uvicorn + Socket.IO | Real-Time Monitoring: ENABLED\n")
        uvicorn.run("reaper.web.app_async:socket_app", host=host, port=web_port, reload=False)
    finally:
        if engine_proc is not None:
            print("[*] Shutting down Go engine...")
            engine_proc.terminate()
            try:
                engine_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                engine_proc.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
