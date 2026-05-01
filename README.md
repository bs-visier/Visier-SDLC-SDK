# Visier SDLC SDK

Python helpers for promoting Visier configuration from a **source** tenant to a **target** tenant using the public [Administration APIs](https://docs.visier.com/developer/apis/administration/) (authenticate, list published production history, export a ZIP, create a draft project, import commits, publish).

## Requirements

- Python 3.9+ (uses modern type hints)

## Install

From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Dependencies: `requests`, `PyYAML`, `python-dotenv` (optional; used to load `.env` next to your config).

## Configure

1. Copy `config.yaml.example` to `config.yaml`.
2. Set `profiles.source` and `profiles.target` with each tenant’s `base_url`, `api_key`, `username`, and `password`.
3. Prefer `${ENV_VAR}` placeholders in YAML and keep secrets in the environment or a `.env` file in the same directory as `config.yaml` (see the example file). Do not commit real credentials.

Use `python promote.py --config /path/to/config.yaml` for a non-default file. In your own code, `load_config(None)` reads `VISIER_SDLC_CONFIG` if set, otherwise `config.yaml`.

## Command-line promotion

`promote.py` runs the full flow (steps 0–5) using `profiles.source` and `profiles.target`:

```bash
python promote.py                 # default: export latest published version only
python promote.py --mode latest   # same as default
python promote.py --mode all      # export full published history (one ZIP, oldest→newest)
python promote.py --config /path/to/config.yaml
```

Exit codes: `0` success, `1` missing config, `2` workflow/API error (`VisierSDLCError`).

## Use as a library

Import from the `visier_sdlc` package, for example `VisierClient`, `load_config`, `run_sdlc_promotion`, and the step helpers `step0_get_secure_token` through `step5_publish_target_project`. See the package docstrings and `promote.py` for a minimal end-to-end example.

## Troubleshooting

Set `VISIER_SDLC_DEBUG=1` to enable extra logging around draft naming and API payloads (look for `[SDLC troubleshooting]` in the log). Unset when finished.

## API references

- [Production versions (code samples)](https://docs.visier.com/developer/apis/administration/production-versions/code-samples.htm)
- [Projects (code samples)](https://docs.visier.com/developer/apis/administration/projects/fundamentals/code-samples.htm)
