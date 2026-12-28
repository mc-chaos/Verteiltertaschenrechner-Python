#!/usr/bin/env python3
"""Validate an oh-my-opencode-slim preset against the live model catalog.

Checks every agent's model exists, is free, is not NVIDIA (by default), and that
its variant is one the model actually supports.

Usage:
  python validate_config.py
  python validate_config.py --preset free
  python validate_config.py --config PATH --catalog cache.json
  python validate_config.py --strict
"""

import argparse
import json
import os
import sys

import common

BUILTIN_AGENTS = {
    "orchestrator",
    "oracle",
    "explorer",
    "designer",
    "fixer",
    "observer",
    "paladin",
    "documenter",
    "validator",
    "judge",
}


def strip_jsonc(text):
    out = []
    i, n = 0, len(text)
    in_str = False
    escape = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
        else:
            out.append(ch)
            i += 1
    # drop trailing commas before } or ]
    cleaned = []
    in_str = False
    escape = False
    for idx, ch in enumerate(out):
        if in_str:
            cleaned.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        if ch == ",":
            nxt = next((c for c in out[idx + 1:] if not c.isspace()), "")
            if nxt in "}]":
                continue
        cleaned.append(ch)
    return "".join(cleaned)


def load_config(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if not text.strip():
        raise SystemExit(f"config is empty: {path}")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        try:
            return json.loads(strip_jsonc(text))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"cannot parse {path}: {exc}")


def resolve_config(explicit):
    if explicit:
        return explicit
    base = os.path.expanduser("~/.config/opencode")
    for name in ("oh-my-opencode-slim.jsonc", "oh-my-opencode-slim.json"):
        candidate = os.path.join(base, name)
        if os.path.exists(candidate):
            return candidate
    raise SystemExit("no oh-my-opencode-slim config found; pass --config")


def model_entries(block):
    """Return (model_ref, variant) pairs for a preset entry.

    Supports both shapes used by oh-my-opencode-slim:
      {"model": "provider/id", "variant": "high"}
      {"model": [{"id": "provider/id", "variant": "high"}, {...}]}
    A list of plain strings is accepted as well. Entries without a model
    (for example an agent that only carries `agents_add`) yield no pairs.
    """
    if not isinstance(block, dict):
        return []
    model = block.get("model")
    if model is None:
        return []
    if isinstance(model, str):
        return [(model, block.get("variant"))]
    entries = []
    if isinstance(model, list):
        for item in model:
            if isinstance(item, str):
                entries.append((item, None))
            elif isinstance(item, dict):
                ref = item.get("id") or item.get("model")
                if ref:
                    entries.append((ref, item.get("variant")))
    return entries


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--preset")
    ap.add_argument("--catalog", help="local catalog json instead of network")
    ap.add_argument("--url", default=common.DEFAULT_URL)
    ap.add_argument("--allow-nvidia", action="store_true")
    ap.add_argument("--strict", action="store_true", help="exit non-zero when an agent has no model")
    args = ap.parse_args()

    path = resolve_config(args.config)
    cfg = load_config(path)
    preset_name = args.preset or cfg.get("preset")
    preset = (cfg.get("presets") or {}).get(preset_name)
    if not preset:
        available = ", ".join(sorted((cfg.get("presets") or {})))
        raise SystemExit(f"preset {preset_name!r} not found in {path}; available: {available or 'none'}")

    if args.catalog:
        with open(args.catalog, encoding="utf-8") as fh:
            catalog = json.load(fh)
    else:
        catalog = common.fetch_catalog(args.url)

    errors, warnings = [], []
    missing = 0
    warned = set()

    def warn_missing(agent):
        """Report one missing model once per preset and agent."""
        nonlocal missing
        key = (preset_name, agent)
        if key in warned:
            return
        warned.add(key)
        print(f"[warn] {preset_name}/{agent}: kein Modell konfiguriert")
        missing += 1

    for agent, block in preset.items():
        if agent == "marketplace":
            continue
        entries = model_entries(block)
        if not entries:
            warn_missing(agent)
            continue
        for position, (model_ref, variant) in enumerate(entries):
            role = "primary" if position == 0 else f"fallback {position}"
            provider, _, model_id = model_ref.partition("/")
            meta = ((catalog.get(provider) or {}).get("models") or {}).get(model_id)
            if not meta:
                errors.append(f"{agent} [{role}]: unknown model {model_ref}")
                continue
            cost = meta.get("cost") or {}
            if cost.get("input", 1) != 0 or cost.get("output", 1) != 0:
                warnings.append(f"{agent} [{role}]: {model_ref} is not free (${cost.get('input')}/${cost.get('output')})")
            if meta.get("status") == "deprecated":
                errors.append(f"{agent} [{role}]: {model_ref} is deprecated")
            if not args.allow_nvidia and common.is_nvidia(model_id, meta):
                errors.append(f"{agent} [{role}]: {model_ref} is an NVIDIA model (excluded by policy)")
            allowed = common.variants(meta)
            if variant and variant not in allowed:
                errors.append(
                    f"{agent} [{role}]: variant {variant!r} not supported by {model_ref} (allowed: {allowed or 'none'})"
                )
            if not variant and len(allowed) > 1:
                warnings.append(f"{agent} [{role}]: {model_ref} supports variants {allowed}; none set")
            print(
                f"{agent:12} {role:11} {model_ref:42} variant={variant or '-':6} "
                f"ctx={common.context_limit(meta) // 1000}K  {meta.get('name')}"
            )

    marketplace = preset.get("marketplace") or {}
    for entry in marketplace.get("agents_add") or []:
        if not isinstance(entry, str) or not entry:
            continue
        name = entry.rsplit("/", 1)[-1]
        if not name:
            continue
        entries = model_entries(preset.get(name))
        source = "preset"
        if not entries:
            entries = model_entries((cfg.get("agents") or {}).get(name))
            source = "agents"
        if not entries:
            warn_missing(name)
            continue
        print(f"{preset_name}/{name}: {', '.join(ref for ref, _ in entries)} ({source})")

    for name, block in (cfg.get("agents") or {}).items():
        if name in BUILTIN_AGENTS:
            continue
        entries = model_entries(preset.get(name))
        source = "preset"
        if not entries:
            entries = model_entries(block)
            source = "agents"
        if not entries:
            warn_missing(name)
            continue
        print(f"{preset_name}/{name}: {', '.join(ref for ref, _ in entries)} ({source})")

    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    total_warnings = len(warnings) + missing
    print(
        f"\n{path} preset={preset_name}: {len(errors)} error(s), {total_warnings} warning(s), "
        f"{missing} model warning(s)"
    )
    if errors or (args.strict and missing):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
