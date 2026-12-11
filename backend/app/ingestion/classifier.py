import codecs
import stat
from dataclasses import dataclass
from pathlib import Path
from xml.parsers import expat


@dataclass(frozen=True)
class FileClassification:
    file_format: str
    mime_type: str
    category: str


_SUPPORTED_FORMATS = {
    ".jpg": FileClassification("jpeg", "image/jpeg", "image"),
    ".jpeg": FileClassification("jpeg", "image/jpeg", "image"),
    ".png": FileClassification("png", "image/png", "image"),
    ".svg": FileClassification("svg", "image/svg+xml", "image"),
    ".pdf": FileClassification("pdf", "application/pdf", "document"),
    ".txt": FileClassification("txt", "text/plain", "document"),
}
_SIGNATURES = {
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
    ".png": b"\x89PNG\r\n\x1a\n",
    ".pdf": b"%PDF-",
}
_MAX_INSPECTION_BYTES = 64 * 1024
_SVG_NAMESPACE = "http://www.w3.org/2000/svg"


class _UnsafeSVG(ValueError):
    """An SVG prefix contains an unsupported XML construct."""


def classify_file(path: Path) -> FileClassification:
    """Identify a file's technical format from its extension and bounded content.

    This performs preliminary format identification only. It does not establish
    complete file validity, safety, readability by downstream tools, or meaning.
    """
    if not isinstance(path, Path):
        raise TypeError("path must be a pathlib.Path")

    try:
        file_stat = path.stat()
    except FileNotFoundError as exc:
        raise FileNotFoundError("File does not exist") from exc
    except OSError as exc:
        raise OSError("File cannot be inspected") from exc
    if not stat.S_ISREG(file_stat.st_mode):
        raise ValueError("Path must refer to a regular file")
    if file_stat.st_size == 0:
        raise ValueError("File is empty")

    extension = path.suffix.lower()
    classification = _SUPPORTED_FORMATS.get(extension)
    if classification is None:
        if not extension:
            raise ValueError("File extension is required")
        raise ValueError("Unsupported file extension")

    if extension in _SIGNATURES:
        _verify_signature(path, extension)
    elif extension == ".txt":
        _verify_text(path)
    elif extension == ".svg":
        _verify_svg(path, file_stat.st_size)

    return classification


def _read_prefix(path: Path, size: int) -> bytes:
    try:
        with path.open("rb") as file:
            return file.read(size)
    except FileNotFoundError as exc:
        raise FileNotFoundError("File does not exist") from exc
    except OSError as exc:
        raise OSError("File cannot be read") from exc


def _verify_signature(path: Path, extension: str) -> None:
    expected = _SIGNATURES[extension]
    observed = _read_prefix(path, len(expected))
    if len(observed) < len(expected) or not observed.startswith(expected):
        raise ValueError("File content does not match its extension")


def _verify_text(path: Path) -> None:
    sample = _read_prefix(path, _MAX_INSPECTION_BYTES)
    if b"\x00" in sample:
        raise ValueError("TXT content contains a null byte")

    decoder = codecs.getincrementaldecoder("utf-8-sig")()
    try:
        text = decoder.decode(sample, final=False)
    except UnicodeDecodeError as exc:
        raise ValueError("TXT content is not compatible with UTF-8") from exc
    if not text:
        raise ValueError("TXT content is empty")
    if any(
        (ord(character) < 32 and character not in "\t\n\r\f")
        or 0x7F <= ord(character) <= 0x9F
        for character in text
    ):
        raise ValueError("TXT content contains binary control characters")


def _verify_svg(path: Path, file_size: int) -> None:
    sample = _read_prefix(path, _MAX_INSPECTION_BYTES)
    parser = expat.ParserCreate(namespace_separator="}")
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    root_name: str | None = None

    def reject_doctype(*_args: object) -> None:
        raise _UnsafeSVG("SVG document type declarations are unsupported")

    def reject_entity(*_args: object) -> None:
        raise _UnsafeSVG("SVG entity declarations are unsupported")

    def reject_processing_instruction(*_args: object) -> None:
        raise _UnsafeSVG("SVG processing instructions are unsupported")

    def on_start_element(name: str, _attributes: dict[str, str]) -> None:
        nonlocal root_name
        if root_name is None:
            root_name = name

    parser.StartDoctypeDeclHandler = reject_doctype
    parser.EntityDeclHandler = reject_entity
    parser.UnparsedEntityDeclHandler = reject_entity
    parser.ExternalEntityRefHandler = reject_entity
    parser.ProcessingInstructionHandler = reject_processing_instruction
    parser.StartElementHandler = on_start_element

    try:
        parser.Parse(sample, file_size <= _MAX_INSPECTION_BYTES)
    except _UnsafeSVG as exc:
        raise ValueError(str(exc)) from exc
    except expat.ExpatError as exc:
        raise ValueError("SVG XML is invalid or its root could not be inspected") from exc

    if root_name is None:
        raise ValueError("SVG root was not found in the bounded content sample")

    if "}" in root_name:
        namespace, local_name = root_name.split("}", 1)
        if namespace != _SVG_NAMESPACE or local_name != "svg":
            raise ValueError("XML root is not an SVG element")
    elif root_name != "svg":
        raise ValueError("XML root is not an SVG element")
