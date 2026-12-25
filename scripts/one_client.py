#!/usr/bin/env python3
"""Read-only connection to other apps through One (https://www.withone.ai).

Run it directly to check the setup:  python3 scripts/one_client.py

This repo and its Actions logs are public, so the check prints app names and
pass/fail only. It never prints keys or anything read from a connected app.
Nothing here feeds Emily's published snapshot.

Environment:
  ONE_SECRET          One API key (GitHub Actions secret). Unset = check is skipped.
  ONE_CONNECTION_KEY  Optional: connection to use for one test read.
  ONE_ACTION_ID       Optional: the action's systemId (conn_mod_def::...). Must be a GET.
  ONE_TEST_PATH       Optional: that action's path, placeholders filled in.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE_URL = "https://api.withone.ai"
USER_AGENT = "Paramaribo-Letter-Emily/1.0 (+https://www.paramariboletter.com/emily)"
HINTS = {
    400: "a header is missing, or the path does not fit the action",
    401: "the API key is missing, mistyped or deleted",
    402: "the One plan has reached its monthly call limit",
    403: "the key's access rules block this, or key and connection are in different environments",
    404: "no connection or action matches",
    422: "that action is not a GET (read) action",
    429: "rate limited, try again later",
}


class OneError(RuntimeError):
    """A failure message that is safe to print in a public log."""


class _NoRedirect(HTTPRedirectHandler):
    # urllib would forward X-One-Secret to whatever host a redirect names.
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_open = build_opener(_NoRedirect).open


def _get(path: str, secret: str, headers: dict[str, str] | None = None) -> Any:
    request = Request(
        BASE_URL + path,
        headers={
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
            "X-One-Secret": secret,
            **(headers or {}),
        },
        method="GET",
    )
    try:
        with _open(request, timeout=25) as response:
            body = response.read()
    except HTTPError as exc:
        hint = HINTS.get(exc.code, "unexpected response")
        raise OneError(f"HTTP {exc.code}: {hint}") from None
    except (URLError, OSError):
        raise OneError("could not reach One") from None
    try:
        return json.loads(body)
    except ValueError:
        raise OneError("the response was not JSON") from None


def list_connections(secret: str) -> list[dict[str, Any]]:
    """First 100 connections this key can see."""
    payload = _get("/v1/vault/connections?limit=100", secret)
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise OneError("the connection list had an unexpected format")
    return [row for row in rows if isinstance(row, dict)]


def read_action(path: str, action_id: str, connection_key: str, secret: str) -> Any:
    """Run one GET action. There is deliberately no way to write from here."""
    return _get(
        "/v1/passthrough/" + path.lstrip("/"),
        secret,
        {"X-One-Connection-Key": connection_key, "X-One-Action-Id": action_id},
    )


def main() -> int:
    env = {
        name: os.environ.get(name, "").strip()
        for name in ("ONE_SECRET", "ONE_CONNECTION_KEY", "ONE_ACTION_ID", "ONE_TEST_PATH")
    }
    if not env["ONE_SECRET"]:
        print("SKIPPED: ONE_SECRET is not set yet.")
        return 0
    try:
        connections = list_connections(env["ONE_SECRET"])
        active = sorted({str(c.get("platform", "?")) for c in connections if c.get("active")})
        print("API key: OK")
        print("Active apps: " + (", ".join(active) or "none, connect one in One first"))

        read_settings = [env["ONE_CONNECTION_KEY"], env["ONE_ACTION_ID"], env["ONE_TEST_PATH"]]
        if not any(read_settings):
            print("Test read: SKIPPED (not configured)")
            return 0
        if not all(read_settings):
            raise OneError("test read needs ONE_CONNECTION_KEY, ONE_ACTION_ID and ONE_TEST_PATH")
        read_action(env["ONE_TEST_PATH"], env["ONE_ACTION_ID"], env["ONE_CONNECTION_KEY"], env["ONE_SECRET"])
        print("Test read: OK (contents not shown)")
        return 0
    except OneError as exc:
        print(f"FAILED: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
