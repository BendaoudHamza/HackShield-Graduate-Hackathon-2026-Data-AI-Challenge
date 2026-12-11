"""Install the two official Tesseract language models into the project cache."""
import hashlib
from pathlib import Path
from urllib.request import urlopen


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "data/raw/tessdata"
    target.mkdir(parents=True, exist_ok=True)
    for lang, expected in {
        "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
        "fra": "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca",
    }.items():
        name = lang + ".traineddata"
        with urlopen("https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/" + name,
                     timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Unexpected digest for {name}")
        (target / name).write_bytes(data)
