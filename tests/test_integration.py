"""The integration inside a real Home Assistant test instance."""

from types import SimpleNamespace
from unittest.mock import patch

import datetime as dt
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from homeassistant.components.calendar import DATA_COMPONENT as CALENDAR_DATA, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.rainbird_page.const import DOMAIN
from custom_components.rainbird_page.views import is_local_request

ZONES = [(1, "switch.rain_bird_back_lawn", "Rain Bird Back Lawn Sprinkler"),
         (2, "switch.rain_bird_pots", "Rain Bird Pots Sprinkler")]
HEADERS = {"X-Rainbird-Page": "1"}


def _make_rainbird_entities(hass: HomeAssistant) -> None:
    reg = er.async_get(hass)
    for zone, entity_id, friendly in ZONES:
        reg.async_get_or_create("switch", "rainbird", "uid-%d" % zone, suggested_object_id=entity_id.split(".")[1])
        hass.states.async_set(entity_id, "off", {"zone": zone, "friendly_name": friendly})
    reg.async_get_or_create("number", "rainbird", "delay", suggested_object_id="rain_bird_controller_rain_delay",
                            translation_key="rain_delay")
    hass.states.async_set("number.rain_bird_controller_rain_delay", "2")
    reg.async_get_or_create("binary_sensor", "rainbird", "rain", suggested_object_id="rain_bird_controller_rainsensor",
                            translation_key="rainsensor")
    hass.states.async_set("binary_sensor.rain_bird_controller_rainsensor", "on")
    # a switch from some other integration must be ignored
    hass.states.async_set("switch.not_rainbird", "off", {"zone": 9})


@pytest.fixture
async def setup(hass: HomeAssistant):
    _make_rainbird_entities(hass)
    entry = MockConfigEntry(domain=DOMAIN, data={"title": "My Sprinklers"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_page_is_served_without_login(hass, hass_client_no_auth, setup):
    client = await hass_client_no_auth()
    resp = await client.get("/rainbird")
    assert resp.status == 200
    assert "text/html" in resp.headers["Content-Type"]
    assert "STOP ALL WATERING" in await resp.text()


async def test_status(hass, hass_client_no_auth, setup):
    hass.states.async_set("switch.rain_bird_pots", "on", {"zone": 2, "friendly_name": "Rain Bird Pots Sprinkler"})
    client = await hass_client_no_auth()
    data = await (await client.get("/api/rainbird_page/status")).json()
    assert data["title"] == "My Sprinklers"
    assert data["zones"] == [{"name": "Back Lawn", "on": False, "known": True}, {"name": "Pots", "on": True, "known": True}]
    assert data["rain_delay"] == 2
    assert data["raining"] is True
    assert data["programs"] == [] and data["upcoming"] == []


async def test_water_starts_the_zone(hass, hass_client_no_auth, setup):
    calls = async_mock_service(hass, "rainbird", "start_irrigation")
    client = await hass_client_no_auth()
    resp = await client.post("/api/rainbird_page/water", json={"zone": 1, "minutes": 10}, headers=HEADERS)
    assert resp.status == 200 and (await resp.json()) == {"ok": True}
    assert len(calls) == 1
    assert calls[0].data == {"entity_id": "switch.rain_bird_pots", "duration": 10}


async def test_stop_turns_off(hass, hass_client_no_auth, setup):
    calls = async_mock_service(hass, "switch", "turn_off")
    client = await hass_client_no_auth()
    resp = await client.post("/api/rainbird_page/stop", json={}, headers=HEADERS)
    assert resp.status == 200
    assert len(calls) == 1 and calls[0].data["entity_id"] == "switch.rain_bird_back_lawn"


@pytest.mark.parametrize("body", [{"zone": 5, "minutes": 5}, {"zone": 0, "minutes": 61}, {"zone": 0, "minutes": 0},
                                  {"zone": -1, "minutes": 5}, {"minutes": 5}, {"zone": "x", "minutes": 5}])
async def test_bad_requests_are_refused_and_start_nothing(hass, hass_client_no_auth, setup, body):
    calls = async_mock_service(hass, "rainbird", "start_irrigation")
    client = await hass_client_no_auth()
    resp = await client.post("/api/rainbird_page/water", json=body, headers=HEADERS)
    assert resp.status == 400
    assert calls == []


async def test_writes_need_the_header_and_same_origin(hass, hass_client_no_auth, setup):
    calls = async_mock_service(hass, "rainbird", "start_irrigation")
    stops = async_mock_service(hass, "switch", "turn_off")
    client = await hass_client_no_auth()
    body = {"zone": 0, "minutes": 5}
    assert (await client.post("/api/rainbird_page/water", json=body)).status == 403
    assert (await client.post("/api/rainbird_page/stop", json={})).status == 403
    evil = {**HEADERS, "Origin": "http://evil.example"}
    assert (await client.post("/api/rainbird_page/water", json=body, headers=evil)).status == 403
    assert calls == [] and stops == []


async def test_cloud_remote_access_is_refused(hass, hass_client_no_auth, setup):
    client = await hass_client_no_auth()
    with patch("custom_components.rainbird_page.views.is_cloud_connection", return_value=True):
        assert (await client.get("/rainbird")).status == 403
        assert (await client.get("/api/rainbird_page/status")).status == 403
        assert (await client.post("/api/rainbird_page/stop", json={}, headers=HEADERS)).status == 403


async def test_proxied_request_is_refused(hass, hass_client_no_auth, setup):
    client = await hass_client_no_auth()
    resp = await client.get("/rainbird", headers={"X-Forwarded-For": "8.8.8.8"})
    assert resp.status != 200


@pytest.mark.parametrize("addr,expected", [
    ("127.0.0.1", True), ("::1", True), ("192.168.1.50", True), ("10.0.0.7", True), ("172.20.0.3", True),
    ("100.101.102.103", True), ("169.254.1.1", True), ("::ffff:192.168.1.5", True),
    ("8.8.8.8", False), ("203.0.113.9", False), ("::ffff:8.8.8.8", False), ("2001:db8::1", False), ("", False), ("junk", False)])
def test_is_local_request(hass, addr, expected):
    request = SimpleNamespace(headers={}, remote=addr)
    assert is_local_request(hass, request) is expected


def test_forwarded_headers_make_it_non_local(hass):
    for header in ("X-Forwarded-For", "Forwarded", "X-Real-IP", "CF-Connecting-IP", "X-Forwarded-Host"):
        assert not is_local_request(hass, SimpleNamespace(headers={header: "1"}, remote="192.168.1.5"))


async def test_schedule_from_calendar_both_controller_styles(hass, hass_client_no_auth, setup):
    reg = er.async_get(hass)
    reg.async_get_or_create("calendar", "rainbird", "cal", suggested_object_id="rain_bird_controller")
    tz = dt.timezone(dt.timedelta(hours=10, minutes=30))
    start = dt.datetime.now(tz).replace(hour=3, minute=0, second=0, microsecond=0) + dt.timedelta(days=1)

    class FakeCalendar:
        async def async_get_events(self, hass_, s, e):
            return [CalendarEvent(start=start, end=start + dt.timedelta(minutes=30), summary="PGM A: Zone 2",
                                  description="", rrule="FREQ=DAILY"),
                    CalendarEvent(start=start.date(), end=start.date() + dt.timedelta(days=1), summary="all day")]

    hass.data[CALENDAR_DATA] = SimpleNamespace(get_entity=lambda eid: FakeCalendar())
    client = await hass_client_no_auth()
    data = await (await client.get("/api/rainbird_page/status")).json()
    assert [(p["zone"], p["run"], p["days"]) for p in data["programs"]] == [("Pots", "30 min", "Every day")]
    assert len(data["upcoming"]) == 7


async def test_calendar_failure_does_not_break_the_page(hass, hass_client_no_auth, setup):
    reg = er.async_get(hass)
    reg.async_get_or_create("calendar", "rainbird", "cal", suggested_object_id="rain_bird_controller")

    class Broken:
        async def async_get_events(self, *a):
            raise RuntimeError("controller offline")

    hass.data[CALENDAR_DATA] = SimpleNamespace(get_entity=lambda eid: Broken())
    client = await hass_client_no_auth()
    resp = await client.get("/api/rainbird_page/status")
    assert resp.status == 200
    assert (await resp.json())["programs"] == []


async def test_unloading_stops_the_endpoints(hass, hass_client_no_auth, setup):
    client = await hass_client_no_auth()
    assert (await client.get("/rainbird")).status == 200
    assert await hass.config_entries.async_unload(setup.entry_id)
    assert (await client.get("/rainbird")).status == 404
    assert (await client.get("/api/rainbird_page/status")).status == 404


async def test_config_flow_adds_once(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"title": "Garden"})
    assert result["type"] == "create_entry" and result["data"] == {"title": "Garden"}
    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert again["type"] == "abort" and again["reason"] == "single_instance_allowed"


async def test_title_can_be_changed_in_options(hass, hass_client_no_auth, setup):
    result = await hass.config_entries.options.async_init(setup.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"title": "Renamed"})
    assert result["type"] == "create_entry"
    client = await hass_client_no_auth()
    assert (await (await client.get("/api/rainbird_page/status")).json())["title"] == "Renamed"
