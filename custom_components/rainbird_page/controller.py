"""Reads the Rain Bird integration's entities and starts and stops zones."""

from __future__ import annotations

import datetime as dt
import logging
import time
from typing import Any

from homeassistant.components.calendar import DATA_COMPONENT as CALENDAR_DATA
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from . import schedule
from .const import CACHE_SECONDS, CONF_LINK_NAME, CONF_LINK_URL, CONF_TITLE, DEFAULT_TITLE, MAX_MINUTES

_LOGGER = logging.getLogger(__name__)


class RainbirdPage:
    """Everything the web page needs, built from the Rain Bird integration's entities."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._cache: tuple[float, dict | None] = (0.0, None)

    @property
    def title(self) -> str:
        return self.entry.options.get(
            CONF_TITLE, self.entry.data.get(CONF_TITLE, DEFAULT_TITLE)
        )

    def _setting(self, key: str, default: str = "") -> str:
        return self.entry.options.get(key, self.entry.data.get(key, default)) or default

    @property
    def link_url(self) -> str:
        """Address of the other site's Home Assistant, or '' when none is linked."""
        return self._setting(CONF_LINK_URL)

    @property
    def link_name(self) -> str:
        return self._setting(CONF_LINK_NAME, "Other site") if self.link_url else ""

    @property
    def sites(self) -> list[str]:
        return [self.title] + ([self.link_name] if self.link_url else [])

    # ---- finding the Rain Bird entities ----
    def _registry_entries(self, domain: str) -> list[er.RegistryEntry]:
        reg = er.async_get(self.hass)
        return [
            e
            for e in reg.entities.values()
            if e.platform == "rainbird" and e.domain == domain and not e.disabled_by
        ]

    def _zone_table(self) -> list[tuple[int, str, str]]:
        """(zone number, entity_id, name) in zone order, named as in the Rain Bird app."""
        found = []
        for entry in self._registry_entries("switch"):
            state = self.hass.states.get(entry.entity_id)
            if state and "zone" in state.attributes:
                found.append(
                    (
                        int(state.attributes["zone"]),
                        entry.entity_id,
                        state.attributes.get("friendly_name", ""),
                    )
                )
        found.sort()
        return [(z, eid, schedule.zone_name(friendly, z)) for z, eid, friendly in found]

    def zones(self) -> list[tuple[str, str]]:
        """(entity_id, name) for each zone switch in use, in zone order (stations labelled Unused are left out)."""
        return [(eid, name) for _, eid, name in self._zone_table() if not schedule.is_unused(name)]

    def _entity(self, domain: str, translation_key: str | None = None) -> str | None:
        for entry in self._registry_entries(domain):
            if translation_key is None or entry.translation_key == translation_key:
                return entry.entity_id
        return None

    # ---- status ----
    async def _calendar_data(self, now: dt.datetime, tz: dt.tzinfo) -> dict | None:
        if time.time() - self._cache[0] < CACHE_SECONDS:
            return self._cache[1]
        data = None
        calendar_id = self._entity("calendar")
        if calendar_id:
            try:
                events = await self.async_calendar_events(calendar_id, now, tz)
                names = {z: n for z, _, n in self._zone_table()}
                data = schedule.read(events, names, now, tz)
            except Exception as err:  # noqa: BLE001 - a calendar problem must not break the page
                _LOGGER.warning("Could not read the Rain Bird calendar: %r", err)
        self._cache = (time.time(), data)
        return data

    async def async_calendar_events(
        self, entity_id: str, now: dt.datetime, tz: dt.tzinfo
    ) -> list[dict[str, Any]]:
        """The calendar's next 7 days as plain dicts (the shape schedule.py reads)."""
        entity = self.hass.data[CALENDAR_DATA].get_entity(entity_id)
        if entity is None:
            return []
        start = now.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + dt.timedelta(days=schedule.DAYS)
        out = []
        for ev in await entity.async_get_events(self.hass, start, end):
            if not isinstance(ev.start, dt.datetime):
                continue  # all-day entries
            out.append(
                {
                    "summary": ev.summary,
                    "description": ev.description,
                    "rrule": ev.rrule,
                    "start": {"dateTime": ev.start.isoformat()},
                    "end": {"dateTime": ev.end.isoformat()},
                }
            )
        return out

    async def async_status(self) -> dict[str, Any]:
        """Everything the page shows."""
        tz = dt_util.get_default_time_zone()
        now = dt_util.utcnow()
        zones = []
        for entity_id, name in self.zones():
            state = self.hass.states.get(entity_id)
            zones.append(
                {
                    "name": name,
                    "on": state is not None and state.state == "on",
                    "known": state is not None and state.state in ("on", "off"),
                }
            )
        delay_id = self._entity("number", "rain_delay")
        sensor_id = self._entity("binary_sensor", "rainsensor")
        delay = None
        if delay_id and (state := self.hass.states.get(delay_id)):
            try:
                delay = int(float(state.state))
            except ValueError:
                delay = None
        raining = bool(
            sensor_id
            and (state := self.hass.states.get(sensor_id))
            and state.state == "on"
        )
        out: dict[str, Any] = {
            "title": self.title,
            "zones": zones,
            "rain_delay": delay,
            "raining": raining,
            "programs": [],
            "programs_note": "",
            "upcoming": [],
            "updated": dt_util.now().strftime("%H:%M:%S"),
            "sites": self.sites,
            "site": "local",
        }
        schedule.overlay(out, await self._calendar_data(now, tz), now, tz)
        return out

    # ---- control ----
    async def async_water(self, zone: int, minutes: int) -> None:
        """Start one zone. Raises ValueError for a bad request, HomeAssistantError if the controller refuses."""
        zones = self.zones()
        if not (0 <= zone < len(zones) and 1 <= minutes <= MAX_MINUTES):
            raise ValueError("out of range")
        entity_id, name = zones[zone]
        await self.hass.services.async_call(
            "rainbird",
            "start_irrigation",
            {"entity_id": entity_id, "duration": minutes},
            blocking=True,
        )
        _LOGGER.info("Rain Bird page: %s for %d min", name, minutes)

    async def async_stop(self) -> None:
        """Stop all watering (the integration's turn_off stops everything, whichever zone is named)."""
        zones = self.zones()
        if not zones:
            raise HomeAssistantError("no zones")
        await self.hass.services.async_call(
            "switch", "turn_off", {"entity_id": zones[0][0]}, blocking=True
        )
        _LOGGER.info("Rain Bird page: STOP ALL")
