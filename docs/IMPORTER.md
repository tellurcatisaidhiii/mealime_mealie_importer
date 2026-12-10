# Mealie importer guide

`import_to_mealie.py` sends exported recipe files to Mealie's
`POST /api/recipes/create/html-or-json` endpoint. Mealie currently accepts one raw
schema.org recipe per request, so the script performs the bulk operation sequentially
and records progress after every attempt.

## Create an API token

In Mealie, open **Profile → API Tokens**, or visit:

```text
https://YOUR-MEALIE-HOST/user/profile/api-tokens
```

Create a token and keep it private. Do not place it in this repository or pass it as a
command-line argument.

## Set the token safely

In the terminal where you will run the importer:

```bash
read -s MEALIE_TOKEN
export MEALIE_TOKEN
```

Paste the token at the silent prompt and press Return. The value is kept in the current
shell environment and is not written to disk by the importer.

## Test one recipe first

```bash
python3 import_to_mealie.py \
  --mealie-url https://mealie.example.com/ \
  --recipes mealie-recipes \
  --limit 1
```

Inspect the imported recipe in Mealie before continuing. Confirm that its title,
ingredients, instructions, yield, and image look right.

## Import the remainder

```bash
python3 import_to_mealie.py \
  --mealie-url https://mealie.example.com \
  --recipes mealie-recipes
```

The importer waits 0.25 seconds between requests by default. Increase that delay if
your Mealie server needs more breathing room:

```bash
python3 import_to_mealie.py --mealie-url https://mealie.example.com --delay 1
```

## Resume and troubleshoot

Progress is saved in `mealie-recipes/.state/mealie-import.json`. Rerunning the command
with the same server and recipe directory skips entries already recorded as imported.
Failures are retained in that state file and retried on the next run.

The state file is bound to the Mealie URL used for the run. If importing into another
server, provide a different state path:

```bash
python3 import_to_mealie.py \
  --mealie-url https://another-mealie.example.com \
  --state mealie-recipes/.state/another-server.json
```

Common failures:

- `401 Unauthorized`: the token is missing, expired, or belongs to a user without the
  required household permissions.
- `400 BAD_RECIPE_DATA`: inspect the named JSON file and your Mealie server logs.
- connection timeouts: verify the Mealie URL and any reverse proxy or firewall rules.

Run `python3 import_to_mealie.py --help` for the full option list.
