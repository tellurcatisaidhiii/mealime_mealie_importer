# Mealime to Mealie Importer

Export public recipes from [Mealime](https://www.mealime.com/recipes) as
[schema.org Recipe](https://schema.org/Recipe) JSON and optionally import them into a
self-hosted [Mealie](https://mealie.io/) instance.

This repository includes:

- `mealime_to_mealie.py` — a resumable Mealime scraper with a mandatory minimum
  one-second delay between requests.
- `import_to_mealie.py` — a resumable importer for Mealie's authenticated API.
- `mealie-recipes/` — the exported recipe JSON collection.
- `test_mealime_to_mealie.py` — parser and conversion tests.
- `docs/SCRAPER.md` and `docs/IMPORTER.md` — detailed usage guides.

## Requirements

- Python 3.9 or newer
- No third-party Python packages

## Quick start

Run the tests:

```bash
python3 -m unittest -v
```

Scrape or refresh recipes:

```bash
python3 mealime_to_mealie.py --output mealie-recipes
```

Test one import into Mealie:

```bash
read -s MEALIE_TOKEN
export MEALIE_TOKEN
python3 import_to_mealie.py --mealie-url https://mealie.example.com --limit 1
```

After inspecting that recipe in Mealie, import the remainder:

```bash
python3 import_to_mealie.py --mealie-url https://mealie.example.com
```

See [the scraper guide](docs/SCRAPER.md) and
[the importer guide](docs/IMPORTER.md) for options, recovery behavior, and safety
notes.

## Data and usage

The checked-in recipes were collected from Mealime's publicly accessible recipe
catalog. Review Mealime's terms and applicable copyright rules before redistributing
or using the data. The scraper does not bypass authentication or access controls.

API tokens are read from the environment and are never written to recipe files. Local
scrape/import state under `mealie-recipes/.state/` is intentionally ignored by Git.
