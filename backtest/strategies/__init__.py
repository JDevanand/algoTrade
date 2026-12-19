"""Strategy library. Every module in this folder is loaded automatically.

To add a strategy, copy ``_template.py`` to a new file such as
``my_breakout.py``, give it a unique key in ``@strategy(key=...)`` and write
the rules. Files starting with ``_`` (like the template) are not loaded.
"""
from __future__ import annotations

import importlib
import pkgutil

from .base import (  # noqa: F401
    FILTER_MODES,
    PRIMARY_MODE,
    REGISTRY,
    Strategy,
    add_features,
    apply_trend_filter,
)

for _m in pkgutil.iter_modules(__path__):
    if not _m.name.startswith("_") and _m.name != "base":
        importlib.import_module(f"{__name__}.{_m.name}")


def all_strategies() -> list[Strategy]:
    return sorted(REGISTRY.values(), key=lambda s: (s.order, s.key))


def get(key: str) -> Strategy:
    try:
        return REGISTRY[key]
    except KeyError:
        raise KeyError(f"No strategy '{key}'. Available: {', '.join(sorted(REGISTRY))}") from None
