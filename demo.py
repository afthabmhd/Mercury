import subprocess
import sys
import time
import signal
import webbrowser

NODES = [
    {"config": "node_0.toml", "port": 8000},
    {"config": "node_1.toml", "port": 8001},
    {"config": "node_2.toml", "port": 8002},
    {"config": "node_3.toml", "port": 8003},
]

procs = []


def start_bus():
    p = subprocess.Popen(
        [sys.executable, "run_bus.py"],
        stdout=sys.stdout,
        stderr=sys.stderr,
    )
    print(f"[BUS] started (pid {p.pid})")
    return p


def start_node(config: str, port: int):
    # Pass CONFIG_PATH in env so backend/main.py can read it
    p = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app",
         "--host", "127.0.0.1", "--port", str(port)],
        env={**__import__("os").environ, "CONFIG_PATH": config},
        stdout=sys.stdout,
        stderr=sys.stderr,
    )
    print(f"[NODE] {config} started on port {port} (pid {p.pid})")
    return p


def shutdown(signum=None, frame=None):
    print("\nShutting down all nodes...")
    for p in procs:
        p.terminate()
    for p in procs:
        try:
            p.wait(timeout=4)
        except subprocess.TimeoutExpired:
            p.kill()
    print("Done.")
    sys.exit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    # Start bus first
    procs.append(start_bus())
    time.sleep(1.0)

    # Start all nodes with staggered startup
    for node in NODES:
        procs.append(start_node(node["config"], node["port"]))
        time.sleep(0.5)

    print("\nAll nodes running.")
    print("Open http://localhost:5173 in your browser (run: cd frontend && npm run dev)")
    print("\nPress Ctrl+C to stop all nodes.\n")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        shutdown()
