"""Config flow: one click to add, with an optional page title and an optional second site to link."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback

from .const import CONF_LINK_NAME, CONF_LINK_URL, CONF_TITLE, DEFAULT_TITLE, DOMAIN
from .relay import normalise_url


def _schema(title: str, link_name: str = "", link_url: str = "") -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(CONF_TITLE, default=title): str,
            vol.Optional(CONF_LINK_NAME, default=link_name): str,
            vol.Optional(CONF_LINK_URL, default=link_url): str,
        }
    )


def _clean(user_input: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Tidy the form. Returns (data, errors)."""
    data = {CONF_TITLE: (user_input.get(CONF_TITLE) or DEFAULT_TITLE).strip() or DEFAULT_TITLE}
    errors: dict[str, str] = {}
    raw = (user_input.get(CONF_LINK_URL) or "").strip()
    if raw:
        url = normalise_url(raw)
        if url is None:
            errors[CONF_LINK_URL] = "invalid_url"
        else:
            data[CONF_LINK_URL] = url
            data[CONF_LINK_NAME] = (user_input.get(CONF_LINK_NAME) or "").strip() or "Other site"
    return data, errors


class RainbirdPageConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add Rain Bird Page."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the page title (and optionally a second site) and create the entry."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = _clean(user_input)
            if not errors:
                return self.async_create_entry(title="Rain Bird Page", data=data)
        return self.async_show_form(
            step_id="user",
            data_schema=_schema(
                (user_input or {}).get(CONF_TITLE, DEFAULT_TITLE),
                (user_input or {}).get(CONF_LINK_NAME, ""),
                (user_input or {}).get(CONF_LINK_URL, ""),
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return RainbirdPageOptionsFlow()


class RainbirdPageOptionsFlow(OptionsFlow):
    """Change the page title or the linked site later."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the title and the linked site."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = _clean(user_input)
            if not errors:
                return self.async_create_entry(data=data)
        e = self.config_entry

        def current(key: str, default: str = "") -> str:
            return e.options.get(key, e.data.get(key, default))

        return self.async_show_form(
            step_id="init",
            data_schema=_schema(
                (user_input or {}).get(CONF_TITLE, current(CONF_TITLE, DEFAULT_TITLE)),
                (user_input or {}).get(CONF_LINK_NAME, current(CONF_LINK_NAME)),
                (user_input or {}).get(CONF_LINK_URL, current(CONF_LINK_URL)),
            ),
            errors=errors,
        )
