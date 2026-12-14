"""HTTP client for the ops-bridge API exposed by the postfix container."""
from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 5.0
AUTH_HEADER = "X-Auth-Token"


class OpsBridgeError(RuntimeError):
    """Raised when the ops-bridge cannot be reached or reports an error."""


class OpsBridgeNotFound(OpsBridgeError):
    """Raised on 404: the requested resource does not exist (nothing to do)."""


class OpsBridgeClient:
    """Thin wrapper around the postfix container's ops-bridge REST API."""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout: float = REQUEST_TIMEOUT,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.ops_bridge_url).rstrip("/")
        self.token = token if token is not None else settings.ops_bridge_token
        self.timeout = timeout

    def _request(self, method: str, path: str, json: Any = None) -> Any:
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.request(
                    method,
                    url,
                    headers={AUTH_HEADER: self.token},
                    json=json,
                )
        except httpx.HTTPError as exc:
            logger.warning("Ops-bridge request %s %s failed: %s", method, path, exc)
            raise OpsBridgeError("ops-bridge is unavailable") from exc
        if response.status_code == 404:
            raise OpsBridgeNotFound(
                f"ops-bridge returned 404 for {method} {path}"
            )
        if response.status_code >= 400:
            raise OpsBridgeError(
                f"ops-bridge returned {response.status_code} for {method} {path}"
            )
        if method == "DELETE" or not response.content:
            return {}
        try:
            return response.json()
        except ValueError as exc:
            raise OpsBridgeError("ops-bridge returned invalid JSON") from exc

    def list_queue(self) -> list[dict[str, Any]]:
        payload = self._request("GET", "/queue")
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            raise OpsBridgeError("ops-bridge returned an unexpected queue payload")
        return [item for item in items if isinstance(item, dict)]

    def flush_queue(self) -> None:
        self._request("POST", "/queue/flush")

    def delete_item(self, item_id: str) -> None:
        self._request("DELETE", f"/queue/{item_id}")

    def purge_mailbox(self, email: str) -> dict[str, Any]:
        """Move the Maildir of ``email`` away (404 = nothing to purge)."""
        return self._purge("/mailbox/purge", {"email": email})

    def purge_domain(self, domain: str) -> dict[str, Any]:
        """Move the mail directory tree of ``domain`` away (404 = nothing)."""
        return self._purge("/domain/purge", {"domain": domain})

    def _purge(self, path: str, body: dict[str, str]) -> dict[str, Any]:
        try:
            payload = self._request("POST", path, json=body)
        except OpsBridgeNotFound:
            # Nothing to clean up: the operation is a no-op, not a failure.
            return {"ok": True, "moved": None}
        return payload if isinstance(payload, dict) else {"ok": True}


def get_ops_bridge() -> OpsBridgeClient:
    """Factory used by the API layer (patchable in tests)."""
    return OpsBridgeClient()
