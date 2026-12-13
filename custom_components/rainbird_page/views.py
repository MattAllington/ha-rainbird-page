"""The web page and its three endpoints. No login, home network only (see is_local_request)."""

from __future__ import annotations

from http import HTTPStatus
import ipaddress
import logging

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.network import is_cloud_connection

from .const import API_BASE, DOMAIN, MAX_MINUTES, PAGE_URL, SITE_LINK, SITE_LOCAL
from .relay import RelayError, relay_post, relay_status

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
    (forwarded headers), and any public address. The page has no password, so this is what keeps it off the internet.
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
        page = self._page()
        site = request.query.get("site", SITE_LOCAL)
        if site == SITE_LINK:
            if not page.link_url:
                return self.json({"error": "no other site is linked"}, HTTPStatus.BAD_REQUEST)
            try:
                data = await relay_status(self.hass, page.link_url)
            except RelayError as err:
                return self.json({"error": str(err), "sites": page.sites, "site": SITE_LINK}, HTTPStatus.BAD_GATEWAY)
            data.update(title=page.link_name, sites=page.sites, site=SITE_LINK)
            return self.json(data)
        if site != SITE_LOCAL:
            return self.json({"error": "unknown site"}, HTTPStatus.BAD_REQUEST)
        try:
            return self.json(await page.async_status())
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
        page = self._page()
        try:
            data = await request.json()
            zone, minutes = int(data["zone"]), int(data["minutes"])
            site = data.get("site", SITE_LOCAL)
            if site == SITE_LINK:
                if not page.link_url:
                    return self.json({"ok": False, "error": "no other site is linked"}, HTTPStatus.BAD_REQUEST)
                if not 0 <= zone < 64 or not 1 <= minutes <= MAX_MINUTES:
                    raise ValueError
                await relay_post(self.hass, page.link_url, "/water", {"zone": zone, "minutes": minutes})
                return self.json({"ok": True})
            if site != SITE_LOCAL:
                raise ValueError
            await page.async_water(zone, minutes)
        except RelayError as err:
            return self.json({"ok": False, "error": str(err)}, HTTPStatus.BAD_GATEWAY)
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
        page = self._page()
        try:
            try:
                site = (await request.json()).get("site", SITE_LOCAL)
            except (ValueError, AttributeError):
                site = SITE_LOCAL
            if site == SITE_LINK:
                if not page.link_url:
                    return self.json({"ok": False, "error": "no other site is linked"}, HTTPStatus.BAD_REQUEST)
                await relay_post(self.hass, page.link_url, "/stop")
                return self.json({"ok": True})
            if site != SITE_LOCAL:
                return self.json({"ok": False, "error": "bad request"}, HTTPStatus.BAD_REQUEST)
            await page.async_stop()
        except RelayError as err:
            return self.json({"ok": False, "error": str(err)}, HTTPStatus.BAD_GATEWAY)
        except HomeAssistantError as err:
            _LOGGER.warning("Rain Bird page: stop refused: %s", err)
            return self.json(
                {"ok": False, "error": "controller did not accept it (busy?). Try again."},
                HTTPStatus.BAD_GATEWAY,
            )
        return self.json({"ok": True})
