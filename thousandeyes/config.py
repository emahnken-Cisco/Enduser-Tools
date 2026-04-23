"""Environment-driven configuration loader for ThousandEyes tooling."""

from __future__ import annotations

import os
from typing import Optional

from dotenv import load_dotenv

from .client import (
    DEFAULT_BASE_URL,
    DEFAULT_MAX_RETRIES,
    DEFAULT_TIMEOUT_SECONDS,
    ThousandEyesClientConfig,
)


def load_config(dotenv_path: Optional[str] = None) -> ThousandEyesClientConfig:
    """Load client configuration from `.env` and process environment.

    Raises:
        RuntimeError: if the bearer token is missing.
    """
    load_dotenv(dotenv_path=dotenv_path, override=False)

    token = (os.getenv("THOUSANDEYES_BEARER_TOKEN") or "").strip()
    if not token:
        raise RuntimeError(
            "THOUSANDEYES_BEARER_TOKEN is not set. Copy .env.example to .env "
            "and add your OAuth Bearer token."
        )

    base_url = (os.getenv("THOUSANDEYES_API_BASE_URL") or DEFAULT_BASE_URL).strip()
    aid_raw = (os.getenv("THOUSANDEYES_AID") or "").strip() or None

    timeout_raw = (os.getenv("THOUSANDEYES_HTTP_TIMEOUT") or "").strip()
    if timeout_raw:
        try:
            timeout = int(timeout_raw)
        except ValueError as exc:
            raise RuntimeError(
                "THOUSANDEYES_HTTP_TIMEOUT must be an integer number of seconds."
            ) from exc
    else:
        timeout = DEFAULT_TIMEOUT_SECONDS

    retries_raw = (os.getenv("THOUSANDEYES_MAX_RETRIES") or "").strip()
    if retries_raw:
        try:
            max_retries = int(retries_raw)
        except ValueError as exc:
            raise RuntimeError(
                "THOUSANDEYES_MAX_RETRIES must be a non-negative integer."
            ) from exc
        if max_retries < 0:
            raise RuntimeError("THOUSANDEYES_MAX_RETRIES must be >= 0.")
    else:
        max_retries = DEFAULT_MAX_RETRIES

    return ThousandEyesClientConfig(
        bearer_token=token,
        base_url=base_url,
        aid=aid_raw,
        timeout=timeout,
        max_retries=max_retries,
    )
