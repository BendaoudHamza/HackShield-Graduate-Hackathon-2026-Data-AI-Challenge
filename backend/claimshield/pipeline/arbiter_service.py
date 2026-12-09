"""Private Unix socket transport. The container has no network or attachment mounts."""

import os
import socket
import socketserver
import stat
from pathlib import Path

from .blind import DecisionStore, arbitrate


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(15)
        try:
            packet = DecisionStore.model_validate_json(self.rfile.readline())
            payload = arbitrate(packet).model_dump_json().encode()
        except ValueError:
            payload = b'{"error":"validation_failed"}'
        self.wfile.write(payload + b"\n")


def request_decision(path, packet):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(15)
        sock.connect(path)
        sock.sendall(packet.model_dump_json().encode() + b"\n")
        with sock.makefile("rb") as stream:
            return stream.readline()


if __name__ == "__main__":
    path = Path(os.environ["ARBITER_SOCKET"])
    if path.exists() and stat.S_ISSOCK(path.stat().st_mode):
        path.unlink()
    with socketserver.UnixStreamServer(str(path), Handler) as server:
        server.serve_forever()
