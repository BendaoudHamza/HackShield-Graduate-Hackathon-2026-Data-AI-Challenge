"""Self-hosted image CAPTCHA (no third-party service, works offline).

The challenge text is never sent to the client: the client receives a PNG and an opaque
token = HMAC(secret, nonce|expiry|sha256(answer)). Tokens expire after 5 minutes and are
single-use (nonce kept in memory). Limits: an OCR-equipped bot can defeat a distorted-text
captcha; this is a speed bump, combined with per-IP rate limiting - not a guarantee.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import random
import secrets
import string
import threading
import time

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ALPHABET = "23456789"  # digits only (0/1 removed: confused with O/I) - easy to type on a phone
TTL = 300


class Captcha:
    def __init__(self, secret: bytes):
        self.secret = secret
        self._used: dict[str, float] = {}
        self._lock = threading.Lock()

    def _sig(self, nonce: str, exp: int, answer: str) -> str:
        msg = f"{nonce}|{exp}|{hashlib.sha256(answer.encode()).hexdigest()}".encode()
        return hmac.new(self.secret, msg, hashlib.sha256).hexdigest()

    def new(self) -> dict:
        answer = "".join(secrets.choice(ALPHABET) for _ in range(5))  # 8^5 = 32768 combinations
        nonce, exp = secrets.token_urlsafe(12), int(time.time()) + TTL
        token = f"{nonce}.{exp}.{self._sig(nonce, exp, answer)}"
        return {"token": token, "image": "data:image/png;base64," + base64.b64encode(self._render(answer)).decode(),
                "expires_in": TTL, "_answer": answer}

    def verify(self, token: str, answer: str) -> tuple[bool, str]:
        try:
            nonce, exp_s, sig = token.split(".")
            exp = int(exp_s)
        except (ValueError, AttributeError):
            return False, "captcha invalide"
        if time.time() > exp:
            return False, "captcha expire"
        ans = (answer or "").strip().upper()
        if not hmac.compare_digest(sig, self._sig(nonce, exp, ans)):
            return False, "captcha incorrect"
        with self._lock:
            now = time.time()
            for n, e in list(self._used.items()):
                if e < now:
                    del self._used[n]
            if nonce in self._used:
                return False, "captcha deja utilise"
            self._used[nonce] = exp
        return True, "ok"

    @staticmethod
    def _render(text: str) -> bytes:
        w, h = 300, 100
        img = Image.new("RGB", (w, h), (248, 250, 252))
        d = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("DejaVuSans-Bold.ttf", 60)
        except OSError:
            try:
                font = ImageFont.truetype("arialbd.ttf", 60)  # Windows
            except OSError:
                font = ImageFont.load_default()
        rnd = random.SystemRandom()
        for _ in range(4):  # light noise lines, kept thin so digits stay readable
            d.line([(rnd.randint(0, w), rnd.randint(0, h)), (rnd.randint(0, w), rnd.randint(0, h))],
                   fill=(rnd.randint(170, 210),) * 3, width=2)
        x = 18
        for ch in text:
            glyph = Image.new("RGBA", (64, 84), (0, 0, 0, 0))
            ImageDraw.Draw(glyph).text((8, 4), ch, font=font, fill=(rnd.randint(10, 60), rnd.randint(30, 80), 140))
            glyph = glyph.rotate(rnd.uniform(-15, 15), expand=False, resample=Image.BICUBIC)
            img.paste(glyph, (x, rnd.randint(4, 14)), glyph)
            x += 54
        for _ in range(180):
            d.point((rnd.randint(0, w - 1), rnd.randint(0, h - 1)), fill=(rnd.randint(150, 220),) * 3)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue()
