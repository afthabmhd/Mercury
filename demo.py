"""Starts the bus and all four nodes. Ctrl+C stops everything."""

import os
import secrets
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
PORTS = [8000, 8001, 8002, 8003]


def wait_for(url: str, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            sys.exit(f"A process stopped while starting ({url}). See the error above; "
                     "a common cause is another copy already running.")
        try:
            urllib.request.urlopen(url, timeout=1).close()
            return
        except (urllib.error.URLError, OSError):
            time.sleep(0.1)
    sys.exit(f"{url} did not start within 30 seconds")


def main() -> None:
    env = {**os.environ, "MERCURY_CLUSTER_SECRET": secrets.token_hex(32)}
    processes: list[subprocess.Popen] = []

    def start(args: list[str], **extra: str) -> subprocess.Popen:
        p = subprocess.Popen([sys.executable, *args], cwd=ROOT, env={**env, **extra})
        processes.append(p)
        return p

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        wait_for("http://127.0.0.1:9998/health", start(["run_bus.py"]))
        nodes = [(port, start(["-m", "uvicorn", "--factory", "backend.main:create_app",
                               "--host", "127.0.0.1", "--port", str(port),
                               "--log-level", "warning"], CONFIG_PATH=f"node_{i}.toml"))
                 for i, port in enumerate(PORTS)]
        for port, process in nodes:
            wait_for(f"http://127.0.0.1:{port}/status", process)

        if (ROOT / "frontend" / "dist").is_dir():
            print("\nMercury is running: http://localhost:8000", flush=True)
        else:
            print("\nThe nodes are running, but the interface has not been built. Run:\n"
                  "  cd frontend && npm ci && npm run build\nthen start this again.", flush=True)
        print("Press Ctrl+C to stop.\n", flush=True)
        while all(p.poll() is None for p in processes):
            time.sleep(0.5)
        print("A process stopped, so the rest are being shut down.")
    except KeyboardInterrupt:
        pass
    finally:
        for p in processes:
            p.terminate()
        for p in processes:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
