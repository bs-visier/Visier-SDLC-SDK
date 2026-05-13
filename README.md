# Visier SDLC SDK

Python helpers for promoting Visier configuration from a **source** tenant to a **target** tenant using the public [Administration APIs](https://docs.visier.com/developer/apis/administration/).

The default path is: authenticate both tenants, read published history on the source, export a ZIP, create a draft on the target, import commits, then publish. See [Promotion workflow (steps)](#promotion-workflow-steps) for the exact sequence and API operations.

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

## Promotion workflow (steps)

Steps are numbered the same way as in code (`step0_get_secure_token` … `step5_publish_target_project`). `promote.py` and `run_sdlc_promotion` run them in order and stop on the first error (`VisierSDLCError`).


| Step  | Tenant              | What happens                                                                                                                                                                                                                                                                                                          |
| ----- | ------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **0** | Source, then target | Obtain a secure token (`POST /v1/admin/visierSecureToken`).                                                                                                                                                                                                                                                           |
| **1** | Source              | List published production versions (`GET /v1/admin/production-versions`). The response includes a `publishedVersions` list (newest first). With `**--mode all`**, the SDK pages through the full history and merges it before choosing export ids; with `**--mode latest**` (default), a single listing page is used. |
| **2** | Source              | Request an export ZIP for a chosen version range (`POST /v1/admin/production-versions` with the export operation). For “latest” mode, start and end are typically the same id (the newest row, or another index if you configure it in code). For “all” mode, the range spans oldest→newest in that merged list.      |
| **3** | Target              | Create a new draft project (`POST /v1/admin/projects`).                                                                                                                                                                                                                                                               |
| **4** | Target              | Upload the ZIP into that draft (`PUT /v1/admin/projects/{id}/commits`).                                                                                                                                                                                                                                               |
| **5** | Target              | Commit and publish the draft (`POST /v1/admin/projects/{id}` with `commitAndPublish`).                                                                                                                                                                                                                                |


`**--dry-run`:** runs steps **0–4** only. Step **5** is skipped, so nothing is published. The target still receives a **new draft** with the **import applied**; use that to validate export/import without changing published configuration on the target.

## Command-line promotion

`promote.py` uses `profiles.source` and `profiles.target` from your config. By default it runs **steps 0–5**.

### Options


| Flag            | Meaning                                                                                                                         |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| `--mode latest` | Export only the **most recent** published version from the source (default). See step 1–2 above.                                |
| `--mode all`    | Export **full** published history in one ZIP (paginated list on the source, oldest→newest range).                               |
| `--dry-run`     | Run through **step 4** then **stop**; **omit step 5** (no publish). Still creates a draft on the target and applies the import. |
| `--config PATH` | Config YAML (default: `config.yaml` in the current working directory).                                                          |


Examples:

```bash
python promote.py                              # latest export, full publish (steps 0–5)
python promote.py --mode latest                # same as default
python promote.py --mode all                   # full history export, full publish
python promote.py --dry-run                    # latest export; stop before publish
python promote.py --mode all --dry-run         # full history; stop before publish
python promote.py --config /path/to/config.yaml
```

Exit codes: `0` success, `1` missing config, `2` workflow/API error (`VisierSDLCError`).

## Use as a library

Import from the `visier_sdlc` package, for example `VisierClient`, `load_config`, `run_sdlc_promotion`, `PromotionRequest`, and the step helpers `step0_get_secure_token` through `step5_publish_target_project`. Call `run_sdlc_promotion(source, target, request)` for the full sequence, or invoke individual `stepN_*` functions if you are scripting a custom flow.

Set `PromotionRequest(dry_run=True)` to match `promote.py --dry-run` (then `PromotionResult.publish_result` is `None`). See the package docstrings and `promote.py` for a minimal end-to-end example.

## Troubleshooting

Set `VISIER_SDLC_DEBUG=1` to enable extra logging around draft naming and API payloads (look for `[SDLC troubleshooting]` in the log). Unset when finished.

## Future enhancements

Ideas for later iterations of this SDK (not implemented today):

- **Release versions:** Integrate Visier’s API for managing **Release Versions**—managing Visier product release versions for your tenants—alongside the current workflow.
- **Analytic tenants:** Broaden support so the same patterns can be used for **analytic** tenants as well as **administering** tenants.

## API references

- [Production versions (code samples)](https://docs.visier.com/developer/apis/administration/production-versions/code-samples.htm)
- [Projects (code samples)](https://docs.visier.com/developer/apis/administration/projects/fundamentals/code-samples.htm)

