"""The Cookbook's pinned model list, built from llmfit's by scripts/build_cookbook_catalog.py.

Facts only (sizes, attention shapes, licences, GGUF repositories, download counts),
most downloaded first. llmfit (MIT License, Copyright (c) 2026 Alex Jones) is credited
in NOTICE and in the file's ``source`` header, which records the SHA-256 of what it was
built from.
"""

from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from cookbook.fit import Architecture

PATH = Path(__file__).resolve().parent / "data" / "catalog.json.gz"
USE_CASES = ("general", "coding", "reasoning", "chat", "multimodal", "embedding")


@lru_cache(maxsize=1)
def load() -> dict[str, Any]:
    """The catalogue document: ``source``, ``filter``, ``count`` and ``models``."""
    document = json.loads(gzip.decompress(PATH.read_bytes()))
    if not isinstance(document, dict) or not isinstance(document.get("models"), list):
        raise ValueError("cookbook catalogue: expected an object with a models list")
    return document


def models() -> list[dict[str, Any]]:
    return list(load()["models"])


def source() -> dict[str, Any]:
    return dict(load()["source"])


def architecture(model: dict[str, Any]) -> Architecture:
    return Architecture(
        params_b=float(model["parameters_raw"]) / 1e9,
        context_length=int(model["context_length"]),
        layers=model.get("num_hidden_layers"),
        kv_heads=model.get("num_key_value_heads"),
        head_dim=model.get("head_dim"),
        quantization=str(model.get("quantization") or ""),
    )
