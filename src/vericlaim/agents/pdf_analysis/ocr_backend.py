"""Adaptateur OCR local borné (optionnel) conforme au protocole ``OCRBackend``.

Utilise uniquement les binaires locaux ``tesseract`` et ``pdftoppm`` lorsqu'ils
sont installés sur la machine hôte. N'appelle aucune API payante et ne prétend
jamais qu'un OCR a réussi s'il est absent ou en échec.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from vericlaim.agents.pdf_analysis.agent import PDFAnalysisAgent
from vericlaim.agents.pdf_analysis.models import PDFAnalysisConfig
from vericlaim.schemas.multimodal_contracts import PDFPageReference

TESSERACT_CMD_ENV_VAR = "VERICLAIM_TESSERACT_CMD"
PDFTOPPM_CMD_ENV_VAR = "VERICLAIM_PDFTOPPM_CMD"
DEFAULT_OCR_LANGUAGE = "eng+fra"

_WINDOWS_TESSERACT_FALLBACKS: tuple[Path, ...] = (
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
)


def _windows_registry_path_entries() -> list[Path]:
    """Lit les entrées PATH utilisateur/système Windows si la session courante n'est pas rafraîchie."""
    if sys.platform != "win32":
        return []
    entries: list[Path] = []
    try:
        import winreg

        targets = (
            (winreg.HKEY_CURRENT_USER, r"Environment"),
            (
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
            ),
        )
        for root, subkey in targets:
            try:
                with winreg.OpenKey(root, subkey) as key:
                    raw_path, _ = winreg.QueryValueEx(key, "Path")
            except OSError:
                continue
            for item in str(raw_path).split(";"):
                cleaned = os.path.expandvars(item.strip().strip('"'))
                if cleaned:
                    entries.append(Path(cleaned))
    except Exception:  # noqa: BLE001 — repli sûr si le registre est indisponible
        return []
    return entries


def _resolve_executable(
    binary_name: str,
    *,
    explicit_cmd: str | None,
    env_var: str,
    windows_fallbacks: tuple[Path, ...] = (),
) -> str | None:
    """Résout un exécutable local de manière déterministe sans dépendre d'un redémarrage shell."""
    if explicit_cmd is not None:
        cleaned = explicit_cmd.strip()
        return cleaned or None

    env_val = os.environ.get(env_var, "").strip()
    if env_val:
        resolved_env = shutil.which(env_val) or (env_val if Path(env_val).is_file() else None)
        if resolved_env:
            return resolved_env

    on_path = shutil.which(binary_name)
    if on_path:
        return on_path

    if sys.platform == "win32":
        exe_name = binary_name if binary_name.lower().endswith(".exe") else f"{binary_name}.exe"
        for candidate in windows_fallbacks:
            if candidate.is_file():
                return str(candidate)
        for directory in _windows_registry_path_entries():
            candidate = directory / exe_name
            if candidate.is_file():
                return str(candidate)

    return None


def resolve_tesseract_executable(explicit_cmd: str | None = None) -> str | None:
    """Résout l'exécutable local ``tesseract``."""
    return _resolve_executable(
        "tesseract",
        explicit_cmd=explicit_cmd,
        env_var=TESSERACT_CMD_ENV_VAR,
        windows_fallbacks=_WINDOWS_TESSERACT_FALLBACKS,
    )


def resolve_pdftoppm_executable(explicit_cmd: str | None = None) -> str | None:
    """Résout l'exécutable local ``pdftoppm`` (Poppler)."""
    return _resolve_executable(
        "pdftoppm",
        explicit_cmd=explicit_cmd,
        env_var=PDFTOPPM_CMD_ENV_VAR,
    )


def _rendered_page_sort_key(image_path: Path) -> tuple[int, str]:
    """Trie numériquement les PNG générés par pdftoppm (page-1, page-2, ..., page-10)."""
    stem = image_path.stem
    suffix = stem.rsplit("-", 1)[-1]
    return (int(suffix), stem) if suffix.isdigit() else (10**9, stem)


class TesseractCLIOCRBackend:
    """Adaptateur OCR local optionnel s'appuyant sur ``tesseract`` et ``pdftoppm`` installés."""

    ocr_name: str = "tesseract-cli-ocr"

    def __init__(
        self,
        *,
        tesseract_cmd: str | None = None,
        pdftoppm_cmd: str | None = None,
        language: str = DEFAULT_OCR_LANGUAGE,
        timeout_seconds: float = 15.0,
        max_pages: int = 10,
        dpi: int = 200,
    ) -> None:
        self._tesseract_cmd = resolve_tesseract_executable(tesseract_cmd)
        self._pdftoppm_cmd = resolve_pdftoppm_executable(pdftoppm_cmd)
        self._language = language.strip() or DEFAULT_OCR_LANGUAGE
        self._timeout_seconds = timeout_seconds
        self._max_pages = max_pages
        self._dpi = dpi
        self.ocr_version: str = self._detect_version()

    @property
    def tesseract_cmd(self) -> str | None:
        return self._tesseract_cmd

    @property
    def pdftoppm_cmd(self) -> str | None:
        return self._pdftoppm_cmd

    @property
    def language(self) -> str:
        return self._language

    @classmethod
    def is_available(cls) -> bool:
        """Retourne True uniquement si ``tesseract`` ET ``pdftoppm`` sont disponibles localement."""
        return (
            resolve_tesseract_executable() is not None
            and resolve_pdftoppm_executable() is not None
        )

    def list_languages(self) -> tuple[str, ...]:
        """Retourne les langues installées signalées par ``tesseract --list-langs``."""
        if not self._tesseract_cmd:
            return ()
        try:
            proc = subprocess.run(
                [self._tesseract_cmd, "--list-langs"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5.0,
                check=False,
            )
            lines = [line.strip() for line in (proc.stdout or proc.stderr or "").splitlines()]
            return tuple(
                line for line in lines if line and not line.lower().startswith("list of available")
            )
        except Exception:  # noqa: BLE001
            return ()

    def _detect_version(self) -> str:
        if not self._tesseract_cmd:
            return "unavailable"
        try:
            proc = subprocess.run(
                [self._tesseract_cmd, "--version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5.0,
                check=False,
            )
            first_line = (proc.stdout or proc.stderr or "").splitlines()
            return first_line[0].strip() if first_line else "installed"
        except Exception:  # noqa: BLE001
            return "installed"

    def extract_text(self, pdf_path: Path) -> tuple[str, list[PDFPageReference], float]:
        """Exécute Tesseract sur les pages rendues d'un PDF scanné (borné en temps et pages)."""
        if not self._tesseract_cmd:
            raise RuntimeError("Tesseract OCR binary is not installed on this host.")
        if not self._pdftoppm_cmd:
            raise RuntimeError(
                "PDF rasterizer (pdftoppm) is required alongside Tesseract to OCR PDF pages."
            )

        import tempfile

        page_texts: list[str] = []
        page_refs: list[PDFPageReference] = []

        with tempfile.TemporaryDirectory(prefix="vericlaim-ocr-") as tmp_dir:
            prefix = Path(tmp_dir) / "page"
            render = subprocess.run(
                [
                    self._pdftoppm_cmd,
                    "-png",
                    "-r",
                    str(self._dpi),
                    "-f",
                    "1",
                    "-l",
                    str(self._max_pages),
                    str(pdf_path),
                    str(prefix),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout_seconds,
                check=False,
            )
            if render.returncode != 0:
                raise RuntimeError(f"pdftoppm rendering failed: {render.stderr.strip()}")

            rendered_pages = sorted(
                Path(tmp_dir).glob("page-*.png"),
                key=_rendered_page_sort_key,
            )
            if not rendered_pages:
                raise RuntimeError("pdftoppm produced no rendered page images.")

            for idx, img_file in enumerate(rendered_pages, start=1):
                ocr_proc = subprocess.run(
                    [
                        self._tesseract_cmd,
                        str(img_file),
                        "stdout",
                        "-l",
                        self._language,
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self._timeout_seconds,
                    check=False,
                )
                if ocr_proc.returncode != 0:
                    raise RuntimeError(f"tesseract failed on page {idx}: {ocr_proc.stderr.strip()}")
                page_texts.append(ocr_proc.stdout.strip())
                page_refs.append(
                    PDFPageReference(
                        page_number=idx,
                        section="ocr",
                        source_ref=f"{pdf_path.name}#page={idx}",
                    )
                )

        combined = "\n".join(t for t in page_texts if t)
        confidence = 0.75 if combined.strip() else 0.0
        return combined, page_refs, confidence


def build_default_multimodal_pdf_agent(
    *,
    config: PDFAnalysisConfig | None = None,
    language: str = DEFAULT_OCR_LANGUAGE,
) -> PDFAnalysisAgent:
    """Construit un ``PDFAnalysisAgent`` activant Tesseract CLI uniquement s'il est disponible."""
    effective_cfg = config or PDFAnalysisConfig()
    ocr_backend = (
        TesseractCLIOCRBackend(language=language)
        if effective_cfg.enable_ocr_fallback and TesseractCLIOCRBackend.is_available()
        else None
    )
    return PDFAnalysisAgent(ocr_backend=ocr_backend, config=effective_cfg)
