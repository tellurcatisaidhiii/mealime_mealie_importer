#!/usr/bin/env python3
"""Bulk-import exported schema.org recipe JSON files into Mealie."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


DEFAULT_MEALIE_URL = "https://recipe.kalyndavis.com"
DEFAULT_RECIPES_DIR = Path(__file__).resolve().parent / "mealie-recipes"
# This Mealie host is behind Cloudflare, which rejects non-browser user agents.
USER_AGENT = "Mozilla/5.0 (compatible; MealimeToMealieImporter/1.0)"


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def load_state(path: Path, mealie_url: str) -> dict[str, Any]:
    if not path.exists():
        return {"mealie_url": mealie_url, "imported": {}, "failed": {}}
    state = json.loads(path.read_text(encoding="utf-8"))
    if state.get("mealie_url") != mealie_url:
        raise ValueError(
            f"state belongs to {state.get('mealie_url')!r}, not {mealie_url!r}; "
            "use a different --state file"
        )
    state.setdefault("imported", {})
    state.setdefault("failed", {})
    return state


def build_payload(recipe: dict[str, Any]) -> bytes:
    return json.dumps(
        {
            "data": json.dumps(recipe, ensure_ascii=False),
            "includeTags": True,
            "includeCategories": True,
        }
    ).encode("utf-8")


def import_recipe(mealie_url: str, token: str, recipe: dict[str, Any]) -> str:
    endpoint = mealie_url.rstrip("/") + "/api/recipes/create/html-or-json"
    request = urllib.request.Request(
        endpoint,
        method="POST",
        data=build_payload(recipe),
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Mealie returned HTTP {exc.code}: {detail}") from exc
    value = json.loads(body)
    if not isinstance(value, str) or not value:
        raise RuntimeError(f"unexpected response from Mealie: {body[:500]}")
    return value


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mealie-url", default=DEFAULT_MEALIE_URL)
    parser.add_argument("--recipes", type=Path, default=DEFAULT_RECIPES_DIR)
    parser.add_argument("--token-env", default="MEALIE_TOKEN")
    parser.add_argument("--delay", type=float, default=0.25, help="seconds between imports")
    parser.add_argument("--limit", type=int, help="import at most this many new recipes")
    parser.add_argument("--state", type=Path, help="resumable state file")
    args = parser.parse_args(argv)
    args.mealie_url = args.mealie_url.rstrip("/")
    if args.delay < 0:
        parser.error("--delay cannot be negative")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    token = os.environ.get(args.token_env)
    if not token:
        parser.error(f"API token is missing; set ${args.token_env}")
    args.token = token
    if args.state is None:
        args.state = args.recipes / ".state" / "mealie-import.json"
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    files = sorted(args.recipes.glob("*.json"))
    if not files:
        print(f"No recipe JSON files found in {args.recipes}", file=sys.stderr)
        return 2

    try:
        state = load_state(args.state, args.mealie_url)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Cannot load import state: {exc}", file=sys.stderr)
        return 2

    pending = [path for path in files if path.name not in state["imported"]]
    if args.limit is not None:
        pending = pending[: args.limit]
    print(
        f"Importing {len(pending)} of {len(files)} recipes into {args.mealie_url}",
        file=sys.stderr,
    )

    failures_this_run = 0
    for index, path in enumerate(pending, start=1):
        try:
            recipe = json.loads(path.read_text(encoding="utf-8"))
            print(f"[{index}/{len(pending)}] {recipe.get('name', path.stem)}", file=sys.stderr)
            slug = import_recipe(args.mealie_url, args.token, recipe)
            state["imported"][path.name] = slug
            state["failed"].pop(path.name, None)
        except Exception as exc:
            failures_this_run += 1
            state["failed"][path.name] = f"{type(exc).__name__}: {exc}"
            print(f"  ERROR: {exc}", file=sys.stderr)
        atomic_write_json(args.state, state)
        if index < len(pending) and args.delay:
            time.sleep(args.delay)

    print(
        f"Done: {len(state['imported'])}/{len(files)} imported; "
        f"{failures_this_run} failed this run. State: {args.state}",
        file=sys.stderr,
    )
    return 1 if failures_this_run else 0


if __name__ == "__main__":
    raise SystemExit(main())
