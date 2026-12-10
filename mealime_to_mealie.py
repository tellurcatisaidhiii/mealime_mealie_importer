#!/usr/bin/env python3
"""Scrape public Mealime recipes into Mealie-compatible schema.org JSON.

The scraper deliberately starts at most one Mealime request per second. Existing
recipe files are skipped, so an interrupted run can be resumed safely.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable


CATALOG_URL = "https://www.mealime.com/recipes"
USER_AGENT = "mealime-to-mealie/1.0 (+personal recipe export)"


class NextDataParser(HTMLParser):
    """Extract the JSON stored in Next.js' __NEXT_DATA__ script element."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._inside = False
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag.lower() == "script" and values.get("id") == "__NEXT_DATA__":
            self._inside = True

    def handle_data(self, data: str) -> None:
        if self._inside:
            self._chunks.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._inside:
            self._inside = False

    @property
    def value(self) -> str:
        return "".join(self._chunks)


class CatalogLinkParser(HTMLParser):
    """Collect canonical recipe links and the largest catalog page number."""

    RECIPE_PATH = re.compile(r"^/recipes/[^/?#]+/(?P<id>\d+)$")

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.recipe_urls: list[str] = []
        self.max_page = 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        href = dict(attrs).get("href")
        if not href:
            return
        parsed = urllib.parse.urlparse(href)
        if self.RECIPE_PATH.match(parsed.path):
            self.recipe_urls.append(urllib.parse.urljoin(CATALOG_URL, parsed.path))
        page_values = urllib.parse.parse_qs(parsed.query).get("page", [])
        for value in page_values:
            if value.isdigit():
                self.max_page = max(self.max_page, int(value))


def extract_next_data(html: str) -> dict[str, Any]:
    parser = NextDataParser()
    parser.feed(html)
    if not parser.value:
        raise ValueError("page does not contain a __NEXT_DATA__ payload")
    return json.loads(parser.value)


@dataclass
class RateLimiter:
    delay_seconds: float = 1.0
    _last_started: float | None = None

    def wait(self) -> None:
        if self._last_started is not None:
            remaining = self.delay_seconds - (time.monotonic() - self._last_started)
            if remaining > 0:
                time.sleep(remaining)
        self._last_started = time.monotonic()


class HttpClient:
    def __init__(self, delay_seconds: float = 1.0, retries: int = 3) -> None:
        self.rate_limiter = RateLimiter(delay_seconds)
        self.retries = retries

    def get_text(self, url: str) -> str:
        for attempt in range(self.retries + 1):
            self.rate_limiter.wait()
            request = urllib.request.Request(
                url,
                headers={
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Encoding": "identity",
                    "User-Agent": USER_AGENT,
                },
            )
            try:
                with urllib.request.urlopen(request, timeout=45) as response:
                    return response.read().decode(response.headers.get_content_charset() or "utf-8")
            except urllib.error.HTTPError as exc:
                if exc.code not in {429, 500, 502, 503, 504} or attempt == self.retries:
                    raise
                retry_after = exc.headers.get("Retry-After")
                backoff = float(retry_after) if retry_after and retry_after.isdigit() else 2**attempt
                time.sleep(max(1.0, backoff))
            except (TimeoutError, urllib.error.URLError):
                if attempt == self.retries:
                    raise
                time.sleep(2**attempt)
        raise RuntimeError("unreachable")


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", normalized).strip("-").lower()
    return slug or "recipe"


def parse_catalog_links(html: str) -> tuple[list[str], int]:
    parser = CatalogLinkParser()
    parser.feed(html)
    return list(dict.fromkeys(parser.recipe_urls)), parser.max_page


def discover_recipe_urls(
    client: HttpClient, first_page_html: str, limit: int | None = None
) -> tuple[list[str], bool]:
    urls, max_page = parse_catalog_links(first_page_html)
    if limit is not None and len(urls) >= limit:
        return urls[:limit], False
    for page in range(2, max_page + 1):
        page_url = f"{CATALOG_URL}?page={page}"
        print(f"Discovering catalog page {page}/{max_page}", file=sys.stderr)
        page_urls, _ = parse_catalog_links(client.get_text(page_url))
        urls.extend(page_urls)
        urls = list(dict.fromkeys(urls))
        if limit is not None and len(urls) >= limit:
            return urls[:limit], page == max_page
    return list(dict.fromkeys(urls)), True


def variant_id_from_url(url: str) -> int:
    match = CatalogLinkParser.RECIPE_PATH.match(urllib.parse.urlparse(url).path)
    if not match:
        raise ValueError(f"not a Mealime recipe URL: {url}")
    return int(match.group("id"))


def _unique_nonempty(values: Iterable[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = re.sub(r"\s+", " ", value).strip()
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


def build_ingredients(recipe: dict[str, Any]) -> list[str]:
    # Secondary instruction messages contain quantities even where Mealime's
    # grocery-list line items intentionally omit pantry-staple quantities.
    from_steps = _unique_nonempty(
        line
        for step in recipe.get("instructions") or []
        for line in str(step.get("secondary_message") or "").splitlines()
    )
    present = "\n".join(from_steps).casefold()
    missing: list[str] = []
    for item in recipe.get("line_items") or []:
        name = str(item.get("ingredient_name") or "").strip()
        if not name or name.casefold() in present:
            continue
        quantity = str(item.get("quantity") or "").strip()
        missing.append(" ".join(part for part in (quantity, name) if part))
    return from_steps + _unique_nonempty(missing)


def build_steps(recipe: dict[str, Any]) -> list[dict[str, Any]]:
    """Per-step text plus the ingredient lines Mealime attaches to that step."""
    steps = []
    for step in recipe.get("instructions") or []:
        if not step.get("primary_message"):
            continue
        lines = _unique_nonempty(str(step.get("secondary_message") or "").splitlines())
        steps.append({"text": str(step["primary_message"]).strip(), "ingredients": lines})
    return steps


def _amount(value: Any, unit: str) -> str | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return f"{number:g} {unit}"


def build_nutrition(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    if not raw:
        return None
    mapping = {
        "calories": ("energy", "kcal"),
        "carbohydrateContent": ("carbs", "g"),
        "cholesterolContent": ("cholesterol", "mg"),
        "fatContent": ("fat", "g"),
        "fiberContent": ("fiber", "g"),
        "proteinContent": ("protein", "g"),
        "saturatedFatContent": ("saturated", "g"),
        "sodiumContent": ("sodium", "mg"),
        "sugarContent": ("sugars", "g"),
        "transFatContent": ("transfats", "g"),
        "unsaturatedFatContent": ("polyunsaturated", "g"),
    }
    result = {"@type": "NutritionInformation"}
    for target, (source, unit) in mapping.items():
        amount = _amount(raw.get(source), unit)
        if amount is not None:
            result[target] = amount
    return result if len(result) > 1 else None


def to_schema_recipe(page_data: dict[str, Any], source_url: str) -> dict[str, Any]:
    props = page_data["props"]["pageProps"]
    recipe = props["publishedRecipe"]
    metadata = props.get("schemaMetadata") or {}

    result: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Recipe",
        "name": recipe["name"],
        "author": {"@type": "Organization", "name": "Mealime"},
        "url": props.get("canonicalVariantUrl") or source_url,
        "image": recipe.get("presentation_image_url") or recipe.get("thumbnail_image_url"),
        "recipeYield": f"{recipe.get('serving_count')} servings",
        "totalTime": f"PT{int(recipe.get('cooking_minutes') or 0)}M",
        "recipeIngredient": build_ingredients(recipe),
        "recipeInstructions": [
            {"@type": "HowToStep", "text": str(step["primary_message"]).strip()}
            for step in recipe.get("instructions") or []
            if step.get("primary_message")
        ],
        # Non-standard: used by import_to_mealie.py to link ingredients to steps.
        "x-mealime-steps": build_steps(recipe),
        "tool": [
            {"@type": "HowToTool", "name": tool["name"]}
            for tool in recipe.get("cookwares") or []
            if tool.get("name")
        ],
    }
    optional = {
        "description": metadata.get("description") or recipe.get("blurb") or recipe.get("cooking_tip"),
        "recipeCategory": metadata.get("category"),
        "recipeCuisine": metadata.get("cuisine"),
        "keywords": metadata.get("keywords"),
        "nutrition": build_nutrition(recipe.get("nutrition")),
    }
    result.update({key: value for key, value in optional.items() if value not in (None, "", [])})
    return result


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def delay_type(value: str) -> float:
    delay = float(value)
    if delay < 1.0:
        raise argparse.ArgumentTypeError("delay must be at least 1.0 second")
    return delay


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("mealie-recipes"))
    parser.add_argument("--delay", type=delay_type, default=1.0, help="seconds between Mealime requests (min: 1)")
    parser.add_argument("--limit", type=int, help="scrape only this many recipes")
    parser.add_argument("--overwrite", action="store_true", help="re-fetch recipes already in the output folder")
    parser.add_argument(
        "--refresh-catalog",
        action="store_true",
        help="ignore the cached catalog URL list and discover it again",
    )
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    client = HttpClient(delay_seconds=args.delay)
    state_dir = args.output / ".state"
    catalog_cache = state_dir / "catalog.json"
    if catalog_cache.exists() and not args.refresh_catalog:
        urls = json.loads(catalog_cache.read_text(encoding="utf-8"))["urls"]
        print(f"Using cached catalog with {len(urls)} recipes", file=sys.stderr)
    else:
        print(f"Fetching catalog: {CATALOG_URL}", file=sys.stderr)
        first_page_html = client.get_text(CATALOG_URL)
        urls, complete_catalog = discover_recipe_urls(client, first_page_html, args.limit)
        if complete_catalog:
            atomic_write_json(catalog_cache, {"source": CATALOG_URL, "urls": urls})
        print(f"Discovered {len(urls)} recipes", file=sys.stderr)
    if args.limit is not None:
        urls = urls[: args.limit]

    args.output.mkdir(parents=True, exist_ok=True)
    failures: list[dict[str, str]] = []
    completed = 0
    for index, url in enumerate(urls, start=1):
        variant_id = variant_id_from_url(url)
        existing = list(args.output.glob(f"{variant_id}-*.json"))
        if existing and not args.overwrite:
            print(f"[{index}/{len(urls)}] skip {existing[0].stem}", file=sys.stderr)
            continue

        print(f"[{index}/{len(urls)}] fetch {url}", file=sys.stderr)
        try:
            page_data = extract_next_data(client.get_text(url))
            recipe = to_schema_recipe(page_data, url)
            destination = args.output / f"{variant_id}-{slugify(str(recipe['name']))}.json"
            atomic_write_json(destination, recipe)
            completed += 1
        except Exception as exc:  # Continue the bulk run and record actionable failures.
            failures.append({"url": url, "error": f"{type(exc).__name__}: {exc}"})
            print(f"  ERROR: {exc}", file=sys.stderr)

    manifest = {
        "source": CATALOG_URL,
        "selected": len(urls),
        "completed_this_run": completed,
        "failed": failures,
    }
    atomic_write_json(state_dir / "manifest.json", manifest)
    print(
        f"Done: {completed} fetched, {len(failures)} failed. Output: {args.output.resolve()}",
        file=sys.stderr,
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
