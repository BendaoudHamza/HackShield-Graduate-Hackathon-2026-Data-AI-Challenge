import stat
from pathlib import Path, PureWindowsPath


def _resolve_directory(directory: Path, name: str) -> Path:
    try:
        resolved = directory.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"{name} must exist and be resolvable") from exc
    if not resolved.is_dir():
        raise NotADirectoryError(f"{name} must be a directory")
    return resolved


def resolve_attachment(path: str, base_dir: Path, allowed_root: Path) -> Path:
    """Resolve a relative attachment reference to a regular file within a trusted root.

    References use forward slashes on every platform. Parent-directory components
    are permitted when the final canonical target remains inside ``allowed_root``.
    """
    if not isinstance(path, str) or not path.strip():
        raise ValueError("Attachment reference must be a non-empty string")
    if "\0" in path:
        raise ValueError("Attachment reference cannot contain a null character")

    windows_path = PureWindowsPath(path)
    if Path(path).is_absolute() or windows_path.drive or windows_path.root:
        raise ValueError("Attachment reference must be relative")
    if "\\" in path:
        raise ValueError("Attachment references must use forward slashes")

    root = _resolve_directory(allowed_root, "allowed_root")
    base = _resolve_directory(base_dir, "base_dir")
    if not base.is_relative_to(root):
        raise PermissionError("base_dir is outside allowed_root")

    try:
        candidate = (base / Path(path)).resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError("Attachment reference cannot be resolved") from exc
    if not candidate.is_relative_to(root):
        raise PermissionError("Attachment resolves outside allowed_root")

    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError as exc:
        raise FileNotFoundError("Attachment file does not exist") from exc
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError("Attachment reference cannot be resolved") from exc
    if not resolved.is_relative_to(root):
        raise PermissionError("Attachment resolves outside allowed_root")

    try:
        mode = resolved.stat().st_mode
    except FileNotFoundError as exc:
        raise FileNotFoundError("Attachment file does not exist") from exc
    except OSError as exc:
        raise OSError("Attachment file cannot be inspected") from exc
    if not stat.S_ISREG(mode):
        raise ValueError("Attachment target must be a regular file")

    return resolved
