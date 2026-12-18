"""Config flow: one click to add, with an optional page title."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback

from .const import CONF_TITLE, DEFAULT_TITLE, DOMAIN


def _schema(default: str) -> vol.Schema:
    return vol.Schema({vol.Optional(CONF_TITLE, default=default): str})


class RainbirdPageConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add Rain Bird Page."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the page title and create the entry."""
        if user_input is not None:
            return self.async_create_entry(
                title="Rain Bird Page",
                data={CONF_TITLE: user_input.get(CONF_TITLE) or DEFAULT_TITLE},
            )
        return self.async_show_form(step_id="user", data_schema=_schema(DEFAULT_TITLE))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        """Return the options flow."""
        return RainbirdPageOptionsFlow()


class RainbirdPageOptionsFlow(OptionsFlow):
    """Change the page title later."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the title."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        current = self.config_entry.options.get(
            CONF_TITLE, self.config_entry.data.get(CONF_TITLE, DEFAULT_TITLE)
        )
        return self.async_show_form(step_id="init", data_schema=_schema(current))
