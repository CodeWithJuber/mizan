"""Build the Cookbook's model catalogue (backend/cookbook/data/catalog.json.gz).

The source is llmfit's model list, ``llmfit-core/data/hf_models.json`` (llmfit, MIT
License, Copyright (c) 2026 Alex Jones, https://github.com/AlexsJones/llmfit), pinned
by commit and SHA-256. Give a copy from a clone at that commit with ``--source``, or
let the script download it from the commit into a new, empty folder. Run it with
``python -I`` so that nothing in the current folder can be imported:

    python -I scripts/build_cookbook_catalog.py            # writes the catalogue
    python -I scripts/build_cookbook_catalog.py --check    # fails if a rebuild differs
    python -I scripts/build_cookbook_catalog.py --source ~/llmfit/llmfit-core/data/hf_models.json

Kept: text-generation and image-text-to-text models with their whole attention shape
(layers, KV heads, head size, context length, parameter count), at least 100,000
downloads on Hugging Face and a licence. Each keeps facts only: no description, model
card or other text a model wrote. ``category`` is llmfit's own use-case bucket
(``UseCase::from_model``), computed here from its fields because the prose it reads
is not kept.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "backend" / "cookbook" / "data" / "catalog.json.gz"
SOURCE = {
    "project": "llmfit",
    "repository": "https://github.com/AlexsJones/llmfit",
    "commit": "95bfc5abfa21944cce647339c0ad2d3494980473",
    "file": "llmfit-core/data/hf_models.json",
    "sha256": "e671aeab755d283f32501eae8bcea24e5f5b0855e5c4a603d0cd5763bb90d6c1",
    "licence": "MIT",
    "copyright": "Copyright (c) 2026 Alex Jones",
}
URL = f"https://raw.githubusercontent.com/AlexsJones/llmfit/{SOURCE['commit']}/{SOURCE['file']}"
PIPELINES = ("text-generation", "image-text-to-text")
SHAPE = ("parameters_raw", "num_hidden_layers", "num_key_value_heads", "head_dim")
FEWEST_DOWNLOADS = 100_000
# A Hugging Face repository id: the Cookbook shows it inside a command to copy.
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
LICENCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+_ ,-]{0,79}")
CAPABILITIES = frozenset({"vision", "tool_use", "audio", "tts"})
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
GGUF_LEVEL = re.compile(r"(?:UD-)?(?:Q\d\w*|IQ\d\w*|F16|BF16|F32)")


def category(entry: dict) -> str:
    """llmfit's UseCase::from_model (llmfit-core/src/models.rs), in its order."""
    name = str(entry.get("name") or "").lower()
    use = str(entry.get("use_case") or "").lower()
    if "embedding" in use or "embed" in name or "bge" in name:
        return "embedding"
    if "code" in name or "code" in use:
        return "coding"
    if "vision" in use or "multimodal" in use:
        return "multimodal"
    if "reason" in use or "chain-of-thought" in use or "deepseek-r1" in name:
        return "reasoning"
    if "chat" in use or "instruction" in use:
        return "chat"
    return "general"


def positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def kept(entry: dict) -> bool:
    return (
        entry.get("pipeline_tag") in PIPELINES
        and all(positive_int(entry.get(key)) for key in (*SHAPE, "context_length"))
        and positive_int(entry.get("hf_downloads"))
        and entry["hf_downloads"] >= FEWEST_DOWNLOADS
        and isinstance(entry.get("license"), str)
        and bool(entry["license"].strip())
        and bool(REPO.fullmatch(str(entry.get("name") or "")))
    )


def own_quantization(entry: dict) -> str:
    """Empty for GGUF weights, offered at every level (cookbook.fit.QUANTS); else the
    label of weights that come quantized (AWQ, GPTQ, MLX, NVFP4…), which run as they are."""
    label = str(entry.get("quantization") or "")
    if entry.get("format") == "gguf" and (GGUF_LEVEL.fullmatch(label) or not label):
        return ""
    return label


def facts(entry: dict) -> dict:
    sources = entry.get("gguf_sources") or []
    first = sources[0] if sources and isinstance(sources[0], dict) else {}
    repo = str(first.get("repo") or "")
    licence = entry["license"].strip()
    released = str(entry.get("release_date") or "")
    is_moe = entry.get("is_moe") is True
    active = entry.get("active_parameters")
    return {
        "name": entry["name"],
        "provider": str(entry.get("provider") or ""),
        "parameters_raw": entry["parameters_raw"],
        "num_hidden_layers": entry["num_hidden_layers"],
        "num_key_value_heads": entry["num_key_value_heads"],
        "head_dim": entry["head_dim"],
        "context_length": entry["context_length"],
        "license": licence if LICENCE.fullmatch(licence) else "other",
        "gguf_repo": repo if REPO.fullmatch(repo) else None,
        "is_moe": is_moe,
        "active_parameters": active if is_moe and positive_int(active) else None,
        "capabilities": sorted(c for c in entry.get("capabilities") or [] if c in CAPABILITIES),
        "release_date": released if DATE.fullmatch(released) else None,
        "hf_downloads": entry["hf_downloads"],
        "format": str(entry.get("format") or ""),
        "quantization": own_quantization(entry),
        "category": category(entry),
    }


def build(raw: bytes) -> bytes:
    digest = hashlib.sha256(raw).hexdigest()
    if digest != SOURCE["sha256"]:
        raise SystemExit(f"hf_models.json: SHA-256 {digest[:16]} is not the pinned one")
    entries = json.loads(raw)
    if not isinstance(entries, list):
        raise SystemExit("hf_models.json: expected a list of models")
    models = [facts(entry) for entry in entries if isinstance(entry, dict) and kept(entry)]
    # Most downloaded first; the name breaks ties so a rebuild is byte for byte.
    models.sort(key=lambda m: (-m["hf_downloads"], m["name"]))
    document = {
        "source": SOURCE,
        "filter": {
            "pipeline_tag": list(PIPELINES),
            "complete": [*SHAPE, "context_length"],
            "hf_downloads_at_least": FEWEST_DOWNLOADS,
            "license": "present",
        },
        "count": len(models),
        "models": models,
    }
    return json.dumps(document, ensure_ascii=False, sort_keys=True, indent=0).encode()


def read_source(path: str | None) -> bytes:
    if path:
        return Path(path).expanduser().read_bytes()
    with tempfile.TemporaryDirectory(prefix="llmfit-") as folder:
        target = Path(folder) / "hf_models.json"
        # The pinned https URL above, nothing a person typed.
        request = urllib.request.Request(URL, headers={"User-Agent": "mizan-cookbook-build"})  # noqa: S310
        with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
            target.write_bytes(response.read(64 * 1024 * 1024))
        return target.read_bytes()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--source", help="llmfit's hf_models.json at the pinned commit")
    parser.add_argument("--check", action="store_true", help="fail if a rebuild differs")
    args = parser.parse_args()
    text = build(read_source(args.source))
    digest = hashlib.sha256(text).hexdigest()
    if args.check:
        shipped = gzip.decompress(OUTPUT.read_bytes()) if OUTPUT.exists() else b""
        same = shipped == text
        print(f"{OUTPUT.name}: {'same' if same else 'differs'} (sha256 {digest[:16]})")
        return 0 if same else 1
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(gzip.compress(text, compresslevel=9, mtime=0))
    count = json.loads(text)["count"]
    print(f"{OUTPUT.name}: {count} models, {OUTPUT.stat().st_size} bytes, sha256 {digest[:16]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
