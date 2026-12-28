#!/usr/bin/env python3
"""Shared helpers: fetch live model metadata from models.dev."""

import json
import urllib.request

DEFAULT_URL = "https://models.dev/api.json"
NVIDIA_MARKERS = ("nemotron", "nvidia/")


def fetch_catalog(url=DEFAULT_URL, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "omoslim-free-model-config"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def free_models(catalog, provider="opencode", include_nvidia=False):
    """Return zero-cost, non-deprecated models for a provider, newest first."""
    models = (catalog.get(provider) or {}).get("models") or {}
    out = []
    for model_id, meta in models.items():
        cost = meta.get("cost") or {}
        if cost.get("input", 1) != 0 or cost.get("output", 1) != 0:
            continue
        if meta.get("status") == "deprecated":
            continue
        if not include_nvidia and is_nvidia(model_id, meta):
            continue
        out.append({"id": model_id, **meta})
    out.sort(key=lambda m: m.get("release_date") or "", reverse=True)
    return out


def is_nvidia(model_id, meta):
    canonical = (meta.get("canonical_model_id") or "").lower()
    family = (meta.get("family") or "").lower()
    mid = model_id.lower()
    return any(m in canonical or m in family or m in mid for m in NVIDIA_MARKERS)


def variants(meta):
    """Selectable effort variants. Toggle-only reasoning models expose none here."""
    opts = meta.get("reasoning_options") or []
    for opt in opts:
        if opt.get("type") == "effort":
            return list(opt.get("values") or [])
    return []


def context_limit(meta):
    return (meta.get("limit") or {}).get("context") or 0


def output_limit(meta):
    return (meta.get("limit") or {}).get("output") or 0


def input_modalities(meta):
    return ",".join(((meta.get("modalities") or {}).get("input")) or [])
