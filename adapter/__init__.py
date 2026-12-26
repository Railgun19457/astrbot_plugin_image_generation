"""Preserve the pre-2.4 import paths without loading a provider twice."""

import sys

from ..core.adapters import providers

__all__ = providers.__all__
for name in __all__:
    cls = getattr(providers, name)
    globals()[name] = cls
    module = sys.modules[cls.__module__]
    short = module.__name__.rsplit(".", 1)[-1]
    globals()[short] = module
    sys.modules[f"{__name__}.{short}"] = module
