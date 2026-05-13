#!/usr/bin/env python3
"""
CLI: load ``config.yaml`` and run the full SDLC promotion (Steps 0–5, or 0–4 with ``--dry-run``).

Usage (from this directory)::

    pip install -r requirements.txt
    source .venv/bin/activate   # if you use a virtual environment
    python promote.py
    python promote.py --mode latest
    python promote.py --mode all
    python promote.py --dry-run

Troubleshooting draft project **name** vs API: set ``VISIER_SDLC_DEBUG=1`` and run again;
look for log lines tagged ``[SDLC troubleshooting]``. Unset the variable (or remove the
guarded ``if visier_sdlc_troubleshoot_logging()`` blocks in the SDK) when done.
"""

from __future__ import annotations

import argparse
import logging
import sys

from visier_sdlc import (
    NewDraftProject,
    PromotionRequest,
    VisierClient,
    get_profile,
    load_config,
    run_sdlc_promotion,
)
from visier_sdlc.exceptions import VisierSDLCError


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run Visier SDLC promotion: export from the source tenant, import on the target tenant, "
            "and publish unless --dry-run is set."
        ),
    )
    parser.add_argument(
        "--mode",
        choices=("latest", "all"),
        default="latest",
        help=(
            "What to export from the source tenant's published history: "
            "'latest' = only the most recent published version; "
            "'all' = full version history in one export (paginated list, oldest→newest range)."
        ),
    )
    parser.add_argument(
        "--config",
        default="config.yaml",
        metavar="PATH",
        help="Path to config YAML (default: config.yaml).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run through Step 4 (import) then stop; do not commit and publish (Step 5).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    try:
        cfg = load_config(args.config)
    except FileNotFoundError:
        print(
            f"Config not found: {args.config!r}\n"
            "Copy config.yaml.example to config.yaml and add credentials, "
            "or pass --config /path/to/config.yaml",
            file=sys.stderr,
        )
        return 1

    source = VisierClient(get_profile(cfg, "source"))
    target = VisierClient(get_profile(cfg, "target"))

    full_history = args.mode == "all"
    # name/description are set in the workflow from source vanity + base URL (and, for
    # --mode latest, the exported version name and id) when auto_draft_naming is set.
    request = PromotionRequest(
        new_project=NewDraftProject(
            name="",
            description="",
            release_version="1",
            ticket_number="",
            version_number=0,
        ),
        export_full_published_history=full_history,
        auto_draft_naming=args.mode,
        dry_run=args.dry_run,
    )
    logging.info(
        "Export mode: %s (full_published_history=%s, dry_run=%s)",
        args.mode,
        full_history,
        args.dry_run,
    )

    try:
        result = run_sdlc_promotion(source, target, request)
    except VisierSDLCError as e:
        print(f"Aborted: {e}", file=sys.stderr)
        return 2

    print("Exported version ids:", result.export_start_version_id, result.export_end_version_id)
    # Step 3 create response: this is the draft `name` / `description` you sent (or auto naming).
    print("Create draft (Step 3) response:", result.new_project)
    # Step 5: Visier often returns a *new* `name` for the published production version, e.g.
    # "Published project through the Project Management API: …" — that is not the Step 3 draft title.
    if result.publish_result is not None:
        print("Publish (Step 5) response:", result.publish_result)
    else:
        print("Publish (Step 5): skipped (--dry-run). Draft id:", result.new_project.get("id"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
