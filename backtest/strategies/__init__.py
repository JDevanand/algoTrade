"""Strategy library. Every module in this folder is loaded automatically.

To add a strategy, copy ``_template.py`` to a new file such as
``my_breakout.py``, give it a unique key in ``@strategy(key=...)`` and write
the rules. Files starting with ``_`` (like the template) are not loaded.
"""
from __future__ import annotations

import importlib
import pkgutil
import sys
import threading

from .base import (  # noqa: F401
    FILTER_MODES,
    PRIMARY_MODE,
    REGISTRY,
    Strategy,
    add_features,
    apply_trend_filter,
)

_lock = threading.Lock()


def _strategy_modules() -> list[str]:
    return [m.name for m in pkgutil.iter_modules(__path__) if not m.name.startswith("_") and m.name != "base"]


def reload_strategies() -> dict[str, str]:
    """Re-scan this folder so new or edited strategy files are used without a restart.

    Returns {file name: error} for files that failed to load; the rest still load.
    """
    errors = {}
    with _lock:
        REGISTRY.clear()
        for name in _strategy_modules():
            full = f"{__name__}.{name}"
            try:
                if full in sys.modules:
                    importlib.reload(sys.modules[full])
                else:
                    importlib.import_module(full)
            except Exception as e:  # a broken file shouldn't hide the others
                errors[f"{name}.py"] = f"{type(e).__name__}: {e}"
    return errors


for _name in _strategy_modules():
    importlib.import_module(f"{__name__}.{_name}")


def all_strategies() -> list[Strategy]:
    return sorted(REGISTRY.values(), key=lambda s: (s.order, s.key))


def get(key: str) -> Strategy:
    try:
        return REGISTRY[key]
    except KeyError:
        raise KeyError(f"No strategy '{key}'. Available: {', '.join(sorted(REGISTRY))}") from None
