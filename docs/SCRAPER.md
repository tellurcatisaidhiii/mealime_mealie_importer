# Scraper guide

`mealime_to_mealie.py` exports Mealime recipes as individual schema.org `Recipe` JSON
files that Mealie can parse.

## Rate limiting

The scraper starts no more than one Mealime request per second. `--delay` defaults to
`1.0` and rejects values below one second. This limit also applies to catalog discovery
and retries.

## Basic usage

Test with one recipe:

```bash
python3 mealime_to_mealie.py --limit 1 --output mealie-recipes
```

Export the complete public catalog:

```bash
python3 mealime_to_mealie.py --output mealie-recipes
```

Increase the delay if desired:

```bash
python3 mealime_to_mealie.py --delay 2 --output mealie-recipes
```

## Output

Each recipe is stored as `<Mealime variant ID>-<recipe-name>.json`. The conversion
preserves the fields exposed by Mealime's public pages, including:

- name, source URL, image, servings, and total time;
- ingredient quantities and instruction steps;
- category, cuisine, keywords, and cookware;
- supported nutrition values.

The `.state/catalog.json` file caches canonical recipe URLs and `.state/manifest.json`
records the last run. State files are local-only and ignored by Git.

## Resume and refresh

Rerun the same command after an interruption. Existing recipe files are skipped and
the cached catalog is reused.

Use `--refresh-catalog` to discover newly published recipes:

```bash
python3 mealime_to_mealie.py --refresh-catalog --output mealie-recipes
```

Use `--overwrite` only when intentionally replacing already exported files:

```bash
python3 mealime_to_mealie.py --refresh-catalog --overwrite --output mealie-recipes
```

Transient HTTP failures are retried with backoff. Individual recipe failures do not
stop a bulk run; they are recorded in the manifest and cause a nonzero exit status.

## Command reference

```bash
python3 mealime_to_mealie.py --help
```
