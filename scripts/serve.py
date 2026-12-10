"""Start VeriClaim over HTTPS (port 8443) plus an HTTP->HTTPS redirect (port 8080).

  python scripts/serve.py              # https://localhost:8443
  python scripts/serve.py --no-redirect
"""
import argparse
import subprocess
import sys
import threading
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def redirect_app(https_port: int):
    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        host = dict(scope["headers"]).get(b"host", b"localhost").decode().split(":")[0]
        target = f"https://{host}:{https_port}{scope['path']}"
        await send({"type": "http.response.start", "status": 308, "headers": [(b"location", target.encode())]})
        await send({"type": "http.response.body", "body": b""})
    return app


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8443)
    ap.add_argument("--http-port", type=int, default=8080)
    ap.add_argument("--no-redirect", action="store_true")
    a = ap.parse_args()
    cert, key = ROOT / "certs" / "cert.pem", ROOT / "certs" / "key.pem"
    if not cert.exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_cert.py")], check=True)
    if not a.no_redirect:
        threading.Thread(target=uvicorn.run, args=(redirect_app(a.port),),
                         kwargs={"host": a.host, "port": a.http_port, "log_level": "warning"}, daemon=True).start()
    print(f"VeriClaim -> https://localhost:{a.port}  (self-signed cert: accept the browser warning once)")
    uvicorn.run("web.app:app", host=a.host, port=a.port, ssl_certfile=str(cert), ssl_keyfile=str(key),
                proxy_headers=False, server_header=False)


if __name__ == "__main__":
    main()
