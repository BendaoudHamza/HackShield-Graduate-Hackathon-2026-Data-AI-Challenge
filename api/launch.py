"""Start the local dashboard and open it when the API is ready."""

import http.client
import json
from pathlib import Path
import subprocess
import sys
import time
import webbrowser

PROJECT_ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}/"


def server_is_ready() -> bool:
    """Return true once the local health endpoint responds successfully."""
    try:
        connection = http.client.HTTPConnection(HOST, PORT, timeout=0.5)
        connection.request("GET", "/health")
        response = connection.getresponse()
        payload = json.loads(response.read())
        connection.close()
        return response.status == 200 and payload.get("status") == "ok"
    except (OSError, ValueError):
        return False


def main() -> int:
    """Run Uvicorn in reload mode and open the browser after startup."""
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "api.main:app",
            "--reload",
            "--host",
            HOST,
            "--port",
            str(PORT),
        ],
        cwd=PROJECT_ROOT,
    )

    try:
        deadline = time.monotonic() + 30
        while server.poll() is None and time.monotonic() < deadline:
            if server_is_ready():
                if not webbrowser.open_new_tab(URL):
                    print(f"Open {URL} in your browser.")
                break
            time.sleep(0.25)
        else:
            if server.poll() is None:
                print(f"The server is still starting. Open {URL} when it is ready.")
        return server.wait()
    except KeyboardInterrupt:
        server.terminate()
        return server.wait()


if __name__ == "__main__":
    raise SystemExit(main())
