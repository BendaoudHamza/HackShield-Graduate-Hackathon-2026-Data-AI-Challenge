"""Container entry point: the VeriClaim web app with the YOLO model loaded once at start.

`vericlaim serve` binds to 127.0.0.1 only, so the container runs uvicorn on this module instead.
"""

from api.main import create_app

app = create_app(warm_vision=True)
