"""Minimal ThousandEyes API client focused on Endpoint Agents.

Security notes:
- The OAuth Bearer token is read from the environment only; it is never logged
  or written to disk by this module.
- All requests are made over HTTPS. The caller may override the base URL, but
  non-HTTPS URLs are rejected.
- A bounded timeout is always applied to outbound requests to prevent hangs.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Dict, Iterator, Optional
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.thousandeyes.com/v7"
DEFAULT_TIMEOUT_SECONDS = 30
MAX_PAGES_SAFETY_LIMIT = 1000
DEFAULT_MAX_RETRIES = 3
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


class ThousandEyesAPIError(RuntimeError):
    """Raised when the ThousandEyes API returns an error response."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class ThousandEyesClientConfig:
    bearer_token: str
    base_url: str = DEFAULT_BASE_URL
    aid: Optional[str] = None
    timeout: int = DEFAULT_TIMEOUT_SECONDS
    max_retries: int = DEFAULT_MAX_RETRIES


class ThousandEyesClient:
    """Thin wrapper around the ThousandEyes REST API."""

    def __init__(self, config: ThousandEyesClientConfig) -> None:
        if not config.bearer_token or not config.bearer_token.strip():
            raise ValueError("A non-empty ThousandEyes bearer token is required.")

        parsed = urlparse(config.base_url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError(
                "base_url must be an HTTPS URL (e.g. https://api.thousandeyes.com/v7)."
            )

        if config.timeout <= 0:
            raise ValueError("timeout must be a positive integer.")

        if config.max_retries < 0:
            raise ValueError("max_retries must be >= 0.")

        self._config = config
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {config.bearer_token}",
                "Accept": "application/json",
                "User-Agent": "enduser-tools-thousandeyes/1.0",
            }
        )

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> "ThousandEyesClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if path.startswith("http://"):
            raise ValueError("Refusing to call non-HTTPS ThousandEyes endpoint.")
        if path.startswith("https://"):
            parsed = urlparse(path)
            if parsed.scheme != "https" or not parsed.netloc:
                raise ValueError("Absolute URLs must be HTTPS with a valid host.")
            url = path
        else:
            url = f"{self._config.base_url.rstrip('/')}/{path.lstrip('/')}"

        merged_params: Dict[str, Any] = {}
        if self._config.aid:
            merged_params["aid"] = self._config.aid
        if params:
            merged_params.update({k: v for k, v in params.items() if v is not None})

        headers: Dict[str, str] = {}
        if json_body is not None:
            headers["Content-Type"] = "application/json"

        last_error: Optional[ThousandEyesAPIError] = None
        for attempt in range(self._config.max_retries + 1):
            try:
                response = self._session.request(
                    method=method,
                    url=url,
                    params=merged_params or None,
                    json=json_body,
                    headers=headers or None,
                    timeout=self._config.timeout,
                )
            except requests.Timeout as exc:
                last_error = ThousandEyesAPIError(
                    f"Request to ThousandEyes timed out after {self._config.timeout}s"
                )
                last_error.__cause__ = exc
                if attempt < self._config.max_retries:
                    backoff_sleep(attempt + 1)
                    continue
                raise last_error from exc
            except requests.RequestException as exc:
                last_error = ThousandEyesAPIError(
                    f"Network error contacting ThousandEyes: {exc}"
                )
                last_error.__cause__ = exc
                if attempt < self._config.max_retries:
                    backoff_sleep(attempt + 1)
                    continue
                raise last_error from exc

            if response.status_code in RETRYABLE_STATUS_CODES and attempt < self._config.max_retries:
                retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                delay = max(retry_after, _exponential_delay(attempt + 1))
                logger.debug(
                    "Retryable status %s on %s %s; sleeping %ss (attempt %d/%d).",
                    response.status_code,
                    method,
                    _log_safe_path(url),
                    delay,
                    attempt + 1,
                    self._config.max_retries,
                )
                time.sleep(delay)
                continue

            if response.status_code == 429:
                retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                raise ThousandEyesAPIError(
                    f"Rate limited by ThousandEyes (HTTP 429). Retry after ~{retry_after}s.",
                    status_code=429,
                )

            if not response.ok:
                detail = _safe_error_detail(response)
                raise ThousandEyesAPIError(
                    f"ThousandEyes API error {response.status_code}: {detail}",
                    status_code=response.status_code,
                )

            if not response.content:
                return {}
            try:
                return response.json()
            except ValueError as exc:
                raise ThousandEyesAPIError(
                    "ThousandEyes returned a non-JSON response."
                ) from exc

        if last_error is not None:
            raise last_error
        raise ThousandEyesAPIError("Exhausted retries contacting ThousandEyes.")

    def list_endpoint_agents(
        self,
        *,
        agent_type: Optional[str] = None,
        include_deleted: bool = False,
        expand: Optional[list[str]] = None,
        max_pages: int = MAX_PAGES_SAFETY_LIMIT,
    ) -> Iterator[Dict[str, Any]]:
        """Yield Endpoint agents, following cursor pagination.

        API reference: GET /endpoint/agents
        """

        params: Dict[str, Any] = {}
        if agent_type:
            params["agentTypes"] = agent_type
        if include_deleted:
            params["includeDeleted"] = "true"
        if expand:
            params["expand"] = ",".join(expand)

        path: Optional[str] = "/endpoint/agents"
        query: Optional[Dict[str, Any]] = params
        pages = 0

        while path is not None:
            pages += 1
            if pages > max_pages:
                raise ThousandEyesAPIError(
                    f"Pagination exceeded safety limit of {max_pages} pages."
                )

            payload = self._request("GET", path, params=query)
            for agent in payload.get("agents", []) or []:
                yield agent

            next_link = _extract_next_link(payload)
            if not next_link:
                return
            path = next_link
            query = None

    def get_endpoint_agent(
        self,
        agent_id: str,
        *,
        expand: Optional[list[str]] = None,
    ) -> Dict[str, Any]:
        """Fetch a single Endpoint agent by ID.

        API reference: GET /endpoint/agents/{agentId}
        """
        _validate_agent_id(agent_id)
        params: Dict[str, Any] = {}
        if expand:
            params["expand"] = ",".join(expand)
        return self._request("GET", f"/endpoint/agents/{agent_id}", params=params)

    def update_endpoint_agent(
        self,
        agent_id: str,
        *,
        name: Optional[str] = None,
        license_type: Optional[str] = None,
        extra_fields: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Update an Endpoint agent (e.g. rename it).

        API reference: PATCH /endpoint/agents/{agentId}
        Only fields the caller provides are sent.
        """
        _validate_agent_id(agent_id)
        body: Dict[str, Any] = {}
        if name is not None:
            body["name"] = _validate_agent_name(name)
        if license_type is not None:
            body["licenseType"] = license_type
        if extra_fields:
            for key, value in extra_fields.items():
                if key in body:
                    continue
                body[key] = value
        if not body:
            raise ValueError("update_endpoint_agent requires at least one field to update.")
        return self._request(
            "PATCH",
            f"/endpoint/agents/{agent_id}",
            json_body=body,
        )


# Display / logging / validation helpers ----------------------------------


AGENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_\-]{1,128}$")
MAX_AGENT_NAME_LEN = 255


def _validate_agent_id(agent_id: str) -> None:
    if not isinstance(agent_id, str) or not AGENT_ID_PATTERN.match(agent_id or ""):
        raise ValueError(
            "agent_id must match ^[A-Za-z0-9_-]{1,128}$ (got an unexpected value)."
        )


def _validate_agent_name(name: str) -> str:
    if not isinstance(name, str):
        raise ValueError("Agent name must be a string.")
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("Agent name must not be empty or whitespace-only.")
    if len(cleaned) > MAX_AGENT_NAME_LEN:
        raise ValueError(
            f"Agent name must be <= {MAX_AGENT_NAME_LEN} characters (got {len(cleaned)})."
        )
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cleaned):
        raise ValueError("Agent name must not contain control characters.")
    return cleaned


def _log_safe_path(url: str) -> str:
    parsed = urlparse(url)
    return parsed.path or url


def _exponential_delay(attempt: int, *, base: float = 1.0, cap: float = 30.0) -> float:
    return min(cap, base * (2 ** max(0, attempt - 1)))


def _extract_next_link(payload: Dict[str, Any]) -> Optional[str]:
    pagination = payload.get("_links") or {}
    next_obj = pagination.get("next") if isinstance(pagination, dict) else None
    if isinstance(next_obj, dict):
        href = next_obj.get("href")
        if isinstance(href, str) and href.startswith("https://"):
            return href
    return None


def _safe_error_detail(response: requests.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        text = (response.text or "").strip()
        return text[:200] if text else "<no body>"
    if isinstance(data, dict):
        for key in ("message", "detail", "error", "title"):
            value = data.get(key)
            if isinstance(value, str) and value:
                return value[:200]
    return str(data)[:200]


def _parse_retry_after(value: Optional[str]) -> int:
    if not value:
        return 1
    try:
        return max(1, int(float(value)))
    except (TypeError, ValueError):
        return 1


def backoff_sleep(attempt: int, *, base: float = 1.0, cap: float = 30.0) -> None:
    """Exponential backoff helper for callers that want to retry 429/5xx."""
    delay = min(cap, base * (2 ** max(0, attempt - 1)))
    time.sleep(delay)
