#!/usr/bin/env python3
"""List current free models for a provider with the facts needed for routing.

Usage:
  python free_models.py                 # table
  python free_models.py --json          # machine readable
  python free_models.py --include-nvidia
"""

import argparse
import json
import sys

import common


def kfmt(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    return f"{n // 1000}K" if n else "-"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="opencode")
    ap.add_argument("--url", default=common.DEFAULT_URL)
    ap.add_argument("--include-nvidia", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    catalog = common.fetch_catalog(args.url)
    models = common.free_models(catalog, args.provider, args.include_nvidia)

    if args.json:
        print(json.dumps(models, indent=2, ensure_ascii=False))
        return 0

    if not models:
        print(f"no free models for provider {args.provider!r}", file=sys.stderr)
        return 1

    rows = []
    for m in models:
        vs = common.variants(m)
        rows.append(
            [
                args.provider + "/" + m["id"],
                kfmt(common.context_limit(m)),
                kfmt(common.output_limit(m)),
                "/".join(vs) if vs else "-",
                common.input_modalities(m) or "-",
                "Y" if m.get("tool_call") else "-",
                m.get("release_date") or "-",
            ]
        )
    headers = ["model", "ctx", "out", "variants", "input", "tools", "released"]
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    line = "  ".join(h.ljust(widths[i]) for i, h in enumerate(headers))
    print(line)
    print("-" * len(line))
    for r in rows:
        print("  ".join(c.ljust(widths[i]) for i, c in enumerate(r)))
    print(f"\n{len(rows)} free models (NVIDIA excluded: {'no' if args.include_nvidia else 'yes'})")
    for m in models:
        desc = m.get("description") or ""
        print(f"- {m['id']}: {desc[:110]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
