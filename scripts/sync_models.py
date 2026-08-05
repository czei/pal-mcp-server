#!/usr/bin/env python3
"""Diff local model configs against live provider /models endpoints.

Catches the case where conf/*_models.json references an identifier the vendor
no longer serves (which is what made debate/auto-mode tool calls hang).

Usage:
    scripts/sync_models.py                # diff all providers, exit non-zero if stale
    scripts/sync_models.py --provider openai
    scripts/sync_models.py --json         # machine-readable output

Env:
    OPENAI_API_KEY, OPENROUTER_API_KEY (optional), GEMINI_API_KEY / GOOGLE_API_KEY
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Callable

import httpx

REPO = Path(__file__).resolve().parent.parent
CONF = REPO / "conf"


def load_local(name: str) -> set[str]:
    path = CONF / name
    if not path.exists():
        return set()
    with path.open() as f:
        data = json.load(f)
    return {m["model_name"] for m in data.get("models", []) if "model_name" in m}


def fetch_openai() -> set[str]:
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY not set")
    r = httpx.get(
        "https://api.openai.com/v1/models",
        headers={"Authorization": f"Bearer {key}"},
        timeout=30.0,
    )
    r.raise_for_status()
    return {m["id"] for m in r.json().get("data", [])}


def fetch_openrouter() -> set[str]:
    # OpenRouter /models is public; include key if present for quota reasons.
    headers = {}
    key = os.environ.get("OPENROUTER_API_KEY")
    if key:
        headers["Authorization"] = f"Bearer {key}"
    r = httpx.get("https://openrouter.ai/api/v1/models", headers=headers, timeout=30.0)
    r.raise_for_status()
    return {m["id"] for m in r.json().get("data", [])}


def fetch_gemini() -> set[str]:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY / GOOGLE_API_KEY not set")
    # Paginated. Normalise "models/foo" -> "foo" to match local conf.
    # Key goes in a header, not a query param: httpx renders the full URL
    # (query string included) into HTTPStatusError, which we surface to stdout.
    names: set[str] = set()
    url = "https://generativelanguage.googleapis.com/v1beta/models"
    headers = {"x-goog-api-key": key}
    params: dict[str, object] = {"pageSize": 100}
    while True:
        r = httpx.get(url, params=params, headers=headers, timeout=30.0)
        r.raise_for_status()
        body = r.json()
        for m in body.get("models", []):
            name = m.get("name", "")
            names.add(name.removeprefix("models/"))
        token = body.get("nextPageToken")
        if not token:
            break
        params["pageToken"] = token
    return names


PROVIDERS: dict[str, tuple[str, Callable[[], set[str]]]] = {
    "openai": ("openai_models.json", fetch_openai),
    "openrouter": ("openrouter_models.json", fetch_openrouter),
    "gemini": ("gemini_models.json", fetch_gemini),
}


_KEY_ENV_VARS = (
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
)


def redact(text: str) -> str:
    """Mask any configured API key that leaked into an error string.

    Backstop only — fetchers should pass keys in headers, which httpx never
    renders into exception text. This catches the case where one doesn't.
    """
    for var in _KEY_ENV_VARS:
        value = os.environ.get(var)
        if value and len(value) >= 8:
            text = text.replace(value, f"[REDACTED:{var}]")
    return text


def diff_one(provider: str) -> dict:
    conf_file, fetcher = PROVIDERS[provider]
    local = load_local(conf_file)
    try:
        live = fetcher()
    except Exception as exc:
        return {"provider": provider, "error": redact(str(exc)), "local": sorted(local)}
    return {
        "provider": provider,
        "conf_file": conf_file,
        "stale": sorted(local - live),  # in conf but not served
        "missing": sorted(live - local),  # served but not in conf
        "common": sorted(local & live),
    }


def print_human(result: dict) -> None:
    p = result["provider"]
    if "error" in result:
        print(f"\n[{p}] ERROR: {result['error']}")
        return
    stale = result["stale"]
    missing = result["missing"]
    print(f"\n[{p}] {result['conf_file']}  (common: {len(result['common'])})")
    if stale:
        print(f"  STALE ({len(stale)}) — in conf but NOT served live:")
        for m in stale:
            print(f"    - {m}")
    else:
        print("  STALE: none")
    if missing:
        # Truncate — OpenRouter has hundreds of models, most irrelevant.
        head = missing[:20]
        print(f"  LIVE-ONLY ({len(missing)}) — served but not in conf (showing first {len(head)}):")
        for m in head:
            print(f"    + {m}")
        if len(missing) > len(head):
            print(f"    ... and {len(missing) - len(head)} more")
    else:
        print("  LIVE-ONLY: none")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=list(PROVIDERS), help="Only check one provider")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    args = parser.parse_args()

    targets = [args.provider] if args.provider else list(PROVIDERS)
    results = [diff_one(p) for p in targets]

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            print_human(r)

    any_stale = any(r.get("stale") for r in results)
    any_error = any("error" in r for r in results)
    return 1 if any_stale or any_error else 0


if __name__ == "__main__":
    sys.exit(main())
