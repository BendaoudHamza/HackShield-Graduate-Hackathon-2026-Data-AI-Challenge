"""Vision on real car photos (VehiDE). Optional: the core pipeline works without it.

Lazy exports: importing this package must stay cheap (scikit-learn is only loaded when a model is used)."""
_LAZY = {"ModelVision": "backends", "OracleVision": "backends", "VisionResult": "backends",
         "load_default_vision": "backends", "PhotoRegistry": "phash", "dhash": "phash"}
__all__ = list(_LAZY)


def __getattr__(name):
    if name in _LAZY:
        import importlib
        return getattr(importlib.import_module(f".{_LAZY[name]}", __name__), name)
    raise AttributeError(name)
