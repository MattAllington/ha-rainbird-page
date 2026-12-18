"""Rain Bird Page: a web page, without a Home Assistant login, for starting and stopping your Rain Bird zones."""

from __future__ import annotations

from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .controller import RainbirdPage
from .views import (
    RainbirdPageView,
    RainbirdStatusView,
    RainbirdStopView,
    RainbirdWaterView,
)


def _read_page() -> str:
    return (Path(__file__).parent / "rainbird.html").read_text(encoding="utf-8")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Rain Bird Page."""
    store = hass.data.setdefault(DOMAIN, {})
    store["html"] = await hass.async_add_executor_job(_read_page)
    store["page"] = RainbirdPage(hass, entry)
    if not store.get("views"):
        # Views cannot be removed once registered, so they are registered once and answer 404 when the entry is unloaded.
        for view in (
            RainbirdPageView,
            RainbirdStatusView,
            RainbirdWaterView,
            RainbirdStopView,
        ):
            hass.http.register_view(view(hass))
        store["views"] = True
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload: the endpoints stop answering."""
    hass.data[DOMAIN]["page"] = None
    return True
