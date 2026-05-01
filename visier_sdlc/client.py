"""
``VisierClient`` — thin wrapper around Visier Administration APIs used in the SDLC flow.

Authentication matches Visier's published samples:

* ``POST /v1/admin/visierSecureToken`` with form fields ``username`` / ``password``
  returns the ASID token as **plain text** (see Visier's ``connector-python``).
* Subsequent calls use headers ``apikey`` and ``Cookie: VisierASIDToken=<token>``.

References:

* https://docs.visier.com/developer/apis/administration/production-versions/code-samples.htm
* https://docs.visier.com/developer/apis/administration/projects/fundamentals/code-samples.htm
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Mapping, MutableMapping

import requests

from visier_sdlc.config import EnvironmentProfile, visier_sdlc_troubleshoot_logging
from visier_sdlc.exceptions import VisierSDLCError

logger = logging.getLogger(__name__)

# Default timeout (seconds) for HTTP calls (exports can be large)
_DEFAULT_TIMEOUT = 120


def _error_message_from_response(response: requests.Response) -> str:
    """Try to surface Visier's JSON error fields; fall back to status + body snippet."""
    text = (response.text or "").strip()
    try:
        data = response.json()
        if isinstance(data, dict):
            msg = data.get("message") or data.get("localizedMessage")
            if msg:
                return str(msg)
    except ValueError:
        pass
    if len(text) > 500:
        text = text[:500] + "…"
    return f"HTTP {response.status_code} {response.reason!r}: {text or '(empty body)'}"


@dataclass
class NewDraftProject:
    """Fields for ``POST /v1/admin/projects`` when creating a blank draft project."""

    name: str
    description: str = ""
    release_version: str = "1"
    ticket_number: str = ""
    version_number: int = 0


class VisierClient:
    """
    API client for one Visier **tenant** — one :class:`EnvironmentProfile` (base URL + credentials).

    Use one client for the *source* tenant and another for the *target* tenant when
    you promote work between them. Call :meth:`authenticate` (Step 0) before other
    methods so the ASID cookie is set, and reuse the same client for multiple calls
    to that tenant.
    """

    def __init__(self, profile: EnvironmentProfile, *, timeout: int = _DEFAULT_TIMEOUT) -> None:
        self._profile = profile
        self._timeout = timeout
        self._session = requests.Session()
        # Populated by authenticate(); the Visier connector stores the token in this cookie name.
        self._asid_token: str | None = None

    @property
    def profile(self) -> EnvironmentProfile:
        return self._profile

    def _base_headers(self) -> dict[str, str]:
        h: dict[str, str] = {"apikey": self._profile.api_key}
        if self._profile.target_tenant_id:
            h["TargetTenantID"] = self._profile.target_tenant_id
        return h

    def _merge_headers(self, extra: Mapping[str, str] | None) -> dict[str, str]:
        merged: dict[str, str] = {**self._base_headers()}
        if extra:
            merged.update(extra)
        return merged

    def authenticate(self) -> str:
        """
        Step 0 — Request an ASID security token and configure the session.

        Endpoint: ``POST /v1/admin/visierSecureToken``
        """
        url = f"{self._profile.base_url}/v1/admin/visierSecureToken"
        form: dict[str, str] = {
            "username": self._profile.username,
            "password": self._profile.password,
        }
        if self._profile.vanity:
            # Some tenants require this; see Visier ``VisierSession._connect_basic``.
            form["vanityName"] = self._profile.vanity
        try:
            # Intentionally not using the Session yet: this endpoint has no ``apikey`` header.
            r = requests.post(
                url,
                data=form,
                timeout=self._timeout,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        except requests.RequestException as e:
            raise VisierSDLCError(f"Network error while requesting token: {e}", step=0) from e

        if not r.ok:
            raise VisierSDLCError(_error_message_from_response(r), step=0)

        # Official Visier Python connector uses the *entire* response body as the token string.
        token = (r.text or "").strip()
        if not token:
            raise VisierSDLCError("Token response was empty", step=0)

        self._asid_token = token
        # Same pattern as Visier's official connector: cookie jar holds the ASID token.
        self._session.cookies["VisierASIDToken"] = token
        self._session.headers.update(self._base_headers())
        logger.info("Obtained ASID token for tenant (base_url=%s)", self._profile.base_url)
        return token

    def _ensure_authenticated(self) -> None:
        if not self._asid_token:
            self.authenticate()

    def get_production_versions(
        self,
        *,
        limit: int = 400,
        start: int = 0,
    ) -> dict[str, Any]:
        """
        Step 1 — List published production versions (newest first).

        ``GET /v1/admin/production-versions``
        """
        self._ensure_authenticated()
        url = f"{self._profile.base_url}/v1/admin/production-versions"
        try:
            r = self._session.get(
                url,
                params={"limit": limit, "start": start},
                timeout=self._timeout,
                headers=self._merge_headers({"Accept": "application/json"}),
            )
        except requests.RequestException as e:
            raise VisierSDLCError(f"Network error: {e}", step=1) from e
        if not r.ok:
            raise VisierSDLCError(_error_message_from_response(r), step=1)
        return r.json()

    def get_all_published_production_versions(
        self,
        *,
        page_size: int = 400,
    ) -> dict[str, Any]:
        """
        List **all** published production versions by following pagination until a page
        is empty or shorter than ``page_size``.

        Returns the same shape as :meth:`get_production_versions` (``publishedVersions`` list),
        with entries in **newest-first** order (Visier’s default for this API).
        """
        self._ensure_authenticated()
        merged: list[dict[str, Any]] = []
        start = 0
        while True:
            page = self.get_production_versions(limit=page_size, start=start)
            batch = page.get("publishedVersions")
            if not isinstance(batch, list) or not batch:
                break
            merged.extend(batch)
            if len(batch) < page_size:
                break
            start += page_size
        return {"publishedVersions": merged}

    def export_production_versions_zip(
        self,
        start_version: str,
        end_version: str,
        excluded_versions: list[str] | None = None,
    ) -> bytes:
        """
        Step 2 — Export a range of production versions as a ZIP (importable into a draft project).

        ``POST /v1/admin/production-versions`` with ``operation: export``.

        * ``start_version`` / ``end_version`` are production version UUIDs defining the
          **inclusive** range to export. For one entry, set both to the same id. For a
          full history on a newest-first list, use the **oldest** id as ``start_version``
          and the **newest** as ``end_version`` (see :meth:`get_all_published_production_versions`).
        * ``excluded_versions`` is optional, per the API.
        """
        self._ensure_authenticated()
        url = f"{self._profile.base_url}/v1/admin/production-versions"
        body: dict[str, Any] = {
            "operation": "export",
            "exportParameters": {
                "startVersion": start_version,
                "endVersion": end_version,
            },
        }
        if excluded_versions:
            body["exportParameters"]["excludedVersions"] = excluded_versions
        # Docs: send Accept for ZIP or JSON (errors) — Visier code samples use ``application/zip`` only;
        # we include JSON so error bodies parse consistently.
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/zip, application/json",
        }
        try:
            r = self._session.post(
                url,
                json=body,
                timeout=self._timeout,
                headers=self._merge_headers(headers),
            )
        except requests.RequestException as e:
            raise VisierSDLCError(f"Network error: {e}", step=2) from e
        if not r.ok:
            raise VisierSDLCError(_error_message_from_response(r), step=2)
        content_type = (r.headers.get("Content-Type") or "").lower()
        if "json" in content_type:
            raise VisierSDLCError(
                "Expected a ZIP file but got JSON. Response may be an error: "
                + _error_message_from_response(r),
                step=2,
            )
        if "zip" not in content_type and r.content[:2] != b"PK":
            # ZIP files usually start with 'PK'. Warn but still return content.
            logger.warning("Unexpected Content-Type for export: %s", r.headers.get("Content-Type"))
        return r.content

    def create_draft_project(self, spec: NewDraftProject) -> dict[str, Any]:
        """
        Step 3 — Create a new blank draft project in this environment.

        ``POST /v1/admin/projects``
        """
        self._ensure_authenticated()
        url = f"{self._profile.base_url}/v1/admin/projects"
        payload: MutableMapping[str, Any] = {
            "name": spec.name,
            "description": spec.description,
            "releaseVersion": spec.release_version,
            "ticketNumber": spec.ticket_number,
            "versionNumber": spec.version_number,
        }
        if visier_sdlc_troubleshoot_logging():
            logger.info(
                "[SDLC troubleshooting] POST /v1/admin/projects payload: %r",
                dict(payload),
            )
        try:
            r = self._session.post(
                url,
                json=payload,
                timeout=self._timeout,
                headers=self._merge_headers(
                    {
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    }
                ),
            )
        except requests.RequestException as e:
            raise VisierSDLCError(f"Network error: {e}", step=3) from e
        if not r.ok:
            raise VisierSDLCError(_error_message_from_response(r), step=3)
        data = r.json() or {}
        # Same idea as :meth:`authenticate` — a normal INFO line so Step 3 isn’t only a banner in the log.
        logger.info(
            "Created draft project id=%s name=%r",
            data.get("id"),
            data.get("name"),
        )
        if visier_sdlc_troubleshoot_logging():
            logger.info("[SDLC troubleshooting] create_draft_project full response: %r", data)
        return data

    def import_commits(self, project_id: str, zip_bytes: bytes) -> dict[str, Any]:
        """
        Step 4 — Import the ZIP from Step 2 into an existing draft project.

        ``PUT /v1/admin/projects/{projectId}/commits`` with body ``application/zip``.
        """
        self._ensure_authenticated()
        url = f"{self._profile.base_url}/v1/admin/projects/{project_id}/commits"
        try:
            r = self._session.put(
                url,
                data=zip_bytes,
                timeout=self._timeout,
                headers=self._merge_headers(
                    {
                        "Content-Type": "application/zip",
                        "Accept": "application/json",
                    }
                ),
            )
        except requests.RequestException as e:
            raise VisierSDLCError(f"Network error: {e}", step=4) from e
        if not r.ok:
            raise VisierSDLCError(_error_message_from_response(r), step=4)
        return r.json()

    def commit_and_publish(self, project_id: str) -> dict[str, Any]:
        """
        Step 5 — Run Visier ``commitAndPublish`` for this tenant (publishes the draft).

        ``POST /v1/admin/projects/{projectId}`` with ``operation: commitAndPublish``.
        """
        self._ensure_authenticated()
        url = f"{self._profile.base_url}/v1/admin/projects/{project_id}"
        body = {"operation": "commitAndPublish"}
        try:
            r = self._session.post(
                url,
                json=body,
                timeout=self._timeout,
                headers=self._merge_headers(
                    {
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    }
                ),
            )
        except requests.RequestException as e:
            raise VisierSDLCError(f"Network error: {e}", step=5) from e
        if not r.ok:
            raise VisierSDLCError(_error_message_from_response(r), step=5)
        return r.json()
