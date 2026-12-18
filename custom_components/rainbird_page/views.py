"""The web page and its three endpoints.

Home network only (see is_local_request) and protected by a passcode, not a Home Assistant login.
"""

from __future__ import annotations

from http import HTTPStatus
import ipaddress
import logging

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.network import is_cloud_connection

from .const import API_BASE, DOMAIN, PAGE_URL
from .passcode import LOCKED, OK, WRONG

_LOGGER = logging.getLogger(__name__)

# Exactly the ranges a home network (or your own Tailscale devices) uses, spelled out on purpose.
_LOCAL_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in (
        "127.0.0.0/8",      # this machine
        "10.0.0.0/8",       # home networks
        "172.16.0.0/12",
        "192.168.0.0/16",
        "169.254.0.0/16",   # link-local
        "100.64.0.0/10",    # Tailscale and other carrier-grade NAT
        "::1/128",
        "fc00::/7",         # IPv6 unique local
        "fe80::/10",        # IPv6 link-local
    )
)
_PROXY_HEADERS = ("X-Forwarded-For", "X-Forwarded-Host", "Forwarded", "X-Real-IP", "CF-Connecting-IP")


def is_local_request(hass: HomeAssistant, request: web.Request) -> bool:
    """True only for a direct request from this home network (or loopback, or Tailscale).

    Refused: Home Assistant Cloud remote access, anything that came through a reverse proxy
    (forwarded headers), and any public address. There is no Home Assistant login, so this is what keeps it off the internet.
    """
    if is_cloud_connection(hass):
        return False
    if any(h in request.headers for h in _PROXY_HEADERS):
        return False
    try:
        ip = ipaddress.ip_address(request.remote or "")
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip in net for net in _LOCAL_NETWORKS if net.version == ip.version)


class _RainbirdView(HomeAssistantView):
    """Base: no Home Assistant login, local requests only."""

    requires_auth = False
    cors_allowed = False

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    def _page(self):
        return self.hass.data.get(DOMAIN, {}).get("page")

    def _refuse_read(self, request: web.Request) -> web.Response | None:
        if self._page() is None:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        if not is_local_request(self.hass, request):
            return self.json({"error": "home network only"}, HTTPStatus.FORBIDDEN)
        return None

    def _refuse_passcode(self, request: web.Request) -> web.Response | None:
        """Everything except the empty page itself needs the passcode, unless that is turned off."""
        page = self._page()
        if not page.passcode_required:
            return None
        if not page.passcode:
            # Nothing is open until a passcode exists (for example after updating from an older version).
            return self.json(
                {
                    "ok": False,
                    "error": "Set a passcode in Home Assistant: Settings, Devices & services, Rain Bird Page, Configure.",
                },
                HTTPStatus.CONFLICT,
            )
        result = page.guard.check(
            page.passcode, request.headers.get("X-Rainbird-Passcode"), request.remote or ""
        )
        if result == OK:
            return None
        if result == LOCKED:
            return self.json(
                {"ok": False, "error": "too many wrong passcodes, wait 5 minutes"},
                HTTPStatus.TOO_MANY_REQUESTS,
            )
        if result == WRONG:
            _LOGGER.warning("Rain Bird page: wrong passcode from %s", request.remote)
        return self.json(
            {"ok": False, "error": "wrong passcode" if result == WRONG else "passcode needed"},
            HTTPStatus.UNAUTHORIZED,
        )

    def _refuse_write(self, request: web.Request) -> web.Response | None:
        """Reads checks plus: a custom header, and if the browser sends an Origin it must be this same address,
        so another website open on a phone cannot make the page do things."""
        if (bad := self._refuse_read(request)) is not None:
            return bad
        if request.headers.get("X-Rainbird-Page") != "1":
            return self.json({"ok": False, "error": "missing header"}, HTTPStatus.FORBIDDEN)
        origin = request.headers.get("Origin")
        if origin and origin.split("://", 1)[-1] != request.headers.get("Host"):
            return self.json({"ok": False, "error": "wrong origin"}, HTTPStatus.FORBIDDEN)
        return None


class RainbirdPageView(_RainbirdView):
    """The HTML page."""

    url = PAGE_URL
    name = "rainbird_page:page"

    async def get(self, request: web.Request) -> web.Response:
        if (bad := self._refuse_read(request)) is not None:
            return bad
        return web.Response(
            text=self.hass.data[DOMAIN]["html"],
            content_type="text/html",
            headers={"Cache-Control": "no-store"},
        )


class RainbirdStatusView(_RainbirdView):
    """Zone state, programs and the week ahead."""

    url = API_BASE + "/status"
    name = "api:rainbird_page:status"

    async def get(self, request: web.Request) -> web.Response:
        if (bad := self._refuse_read(request)) is not None:
            return bad
        if (bad := self._refuse_passcode(request)) is not None:
            return bad
        try:
            return self.json(await self._page().async_status())
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Rain Bird page status failed")
            return self.json({"error": "could not read Home Assistant"}, HTTPStatus.BAD_GATEWAY)


class RainbirdWaterView(_RainbirdView):
    """Start one zone."""

    url = API_BASE + "/water"
    name = "api:rainbird_page:water"

    async def post(self, request: web.Request) -> web.Response:
        if (bad := self._refuse_write(request)) is not None:
            return bad
        if (bad := self._refuse_passcode(request)) is not None:
            return bad
        try:
            data = await request.json()
            zone, minutes = int(data["zone"]), int(data["minutes"])
            await self._page().async_water(zone, minutes)
        except HomeAssistantError as err:
            _LOGGER.warning("Rain Bird page: start refused: %s", err)
            return self.json(
                {"ok": False, "error": "controller did not accept it (busy?). Try again."},
                HTTPStatus.BAD_GATEWAY,
            )
        except (ValueError, KeyError, TypeError):
            return self.json({"ok": False, "error": "bad request"}, HTTPStatus.BAD_REQUEST)
        return self.json({"ok": True})


class RainbirdStopView(_RainbirdView):
    """Stop all watering."""

    url = API_BASE + "/stop"
    name = "api:rainbird_page:stop"

    async def post(self, request: web.Request) -> web.Response:
        if (bad := self._refuse_write(request)) is not None:
            return bad
        if (bad := self._refuse_passcode(request)) is not None:
            return bad
        try:
            await self._page().async_stop()
        except HomeAssistantError as err:
            _LOGGER.warning("Rain Bird page: stop refused: %s", err)
            return self.json(
                {"ok": False, "error": "controller did not accept it (busy?). Try again."},
                HTTPStatus.BAD_GATEWAY,
            )
        return self.json({"ok": True})
