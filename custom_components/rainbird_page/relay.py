"""Talk to the Rain Bird Page of another Home Assistant (a second site), so one page can show both."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any
from urllib.parse import urlsplit

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import API_BASE, RELAY_MAX_BYTES, RELAY_TIMEOUT

_LOGGER = logging.getLogger(__name__)


class RelayError(Exception):
    """The other site could not be reached or refused. The message is safe to show on the page."""


def normalise_url(text: str) -> str | None:
    """'100.1.2.3:8123' or 'http://host:8123/' -> 'http://100.1.2.3:8123'. None if it is not a plain http(s) address."""
    text = (text or "").strip()
    if not text:
        return None
    if "://" not in text:
        text = "http://" + text
    try:
        parts = urlsplit(text)
        host, _ = parts.hostname, parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host or parts.username or parts.password:
        return None
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        return None
    return f"{parts.scheme}://{parts.netloc}"


async def _request(hass: HomeAssistant, method: str, base: str, path: str, body: dict | None) -> dict[str, Any]:
    session = async_get_clientsession(hass)
    kwargs: dict[str, Any] = {"headers": {"X-Rainbird-Page": "1"}}
    if body is not None:
        kwargs["json"] = body
    try:
        async with asyncio.timeout(RELAY_TIMEOUT):
            async with session.request(method, base + API_BASE + path, **kwargs) as resp:
                raw = await resp.content.read(RELAY_MAX_BYTES + 1)
                status = resp.status
    except (aiohttp.ClientError, TimeoutError, OSError) as err:
        _LOGGER.warning("Rain Bird page: other site %s unreachable: %s", base, err)
        raise RelayError("cannot reach the other site") from err
    if len(raw) > RELAY_MAX_BYTES:
        raise RelayError("the other site sent too much data")
    try:
        data = json.loads(raw)
    except ValueError as err:
        raise RelayError("the other site did not answer properly (is Rain Bird Page installed there?)") from err
    if not isinstance(data, dict):
        raise RelayError("the other site did not answer properly")
    if status == 403:
        raise RelayError("the other site refused (it only answers on its home network or Tailscale)")
    if status >= 400 or data.get("ok") is False:
        raise RelayError(str(data.get("error") or "the other site refused"))
    return data


async def relay_status(hass: HomeAssistant, base: str) -> dict[str, Any]:
    return await _request(hass, "GET", base, "/status", None)


async def relay_post(hass: HomeAssistant, base: str, path: str, body: dict | None = None) -> dict[str, Any]:
    return await _request(hass, "POST", base, path, body or {})
