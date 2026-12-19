"""Loader for the blend weights that are kept out of the repository.

The production blend weights (daily picks, horizon strategies, trade-quality
ranking, confidence, flow and news-impact sub-scores, legacy TA/ML blends) are
confidential. Code asks for a named group of weights; the values are read, in
this order, from:

1. the JSON file named by the environment variable ``PRIVATE_WEIGHTS_FILE``;
2. ``config/private_weights.json`` (git-ignored, deployed separately);
3. ``config/private_weights.example.json`` (equal weights, for development).

Every group is normalised so that its weights are non-negative and sum to 1.
A group missing from the file falls back to equal weights.
"""

from __future__ import annotations

import json
import os
import threading
from typing import Dict, Iterable, Tuple

_CONFIG_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config"
)
_PRIVATE_FILE = os.path.join(_CONFIG_DIR, "private_weights.json")
_EXAMPLE_FILE = os.path.join(_CONFIG_DIR, "private_weights.example.json")

_lock = threading.Lock()
_cache: Tuple[Dict[str, dict], str] | None = None


def _read_json(path: str) -> Dict[str, dict]:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return {k: v for k, v in data.items() if isinstance(v, dict)}


def load_all(force_reload: bool = False) -> Tuple[Dict[str, dict], str]:
    """Return (groups, source) where source is 'env', 'private', 'example' or 'default'."""
    global _cache
    with _lock:
        if _cache is not None and not force_reload:
            return _cache
        env_path = os.environ.get("PRIVATE_WEIGHTS_FILE", "").strip()
        candidates = []
        if env_path:
            candidates.append((env_path, "env"))
        candidates += [(_PRIVATE_FILE, "private"), (_EXAMPLE_FILE, "example")]
        for path, source in candidates:
            if os.path.isfile(path):
                try:
                    _cache = (_read_json(path), source)
                    if source == "example":
                        print("⚠️ private_weights: using example (equal) weights - "
                              "production weights are not configured")
                    return _cache
                except (OSError, ValueError) as exc:
                    print(f"⚠️ private_weights: cannot read {os.path.basename(path)}: {exc}")
        _cache = ({}, "default")
        return _cache


def get_value(group: str, key: str, default: float) -> float:
    """A single non-normalised parameter (for example a discount factor)."""
    groups, _source = load_all()
    try:
        return float((groups.get(group) or {}).get(key, default))
    except (TypeError, ValueError):
        return float(default)


def get_weights(group: str, keys: Iterable[str]) -> Dict[str, float]:
    """Weights of one named group, restricted to ``keys`` and normalised to sum 1."""
    keys = tuple(keys)
    if not keys:
        return {}
    groups, _source = load_all()
    raw = groups.get(group) or {}
    values = {}
    for k in keys:
        try:
            values[k] = max(0.0, float(raw.get(k, 0.0)))
        except (TypeError, ValueError):
            values[k] = 0.0
    total = sum(values.values())
    if total <= 0:
        return {k: 1.0 / len(keys) for k in keys}
    return {k: v / total for k, v in values.items()}
