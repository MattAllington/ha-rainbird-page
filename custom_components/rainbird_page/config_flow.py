"""Config flow: one click to add, with an optional page title and passcode."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import CONF_PASSCODE, CONF_TITLE, DEFAULT_TITLE, DOMAIN, MIN_PASSCODE


def _schema(title: str, passcode: str = "") -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(CONF_TITLE, default=title): str,
            # A suggested value, not a default, so that clearing the box removes the passcode.
            vol.Optional(
                CONF_PASSCODE, description={"suggested_value": passcode}
            ): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        }
    )


def _clean(user_input: dict[str, Any]) -> tuple[str, str, dict[str, str]]:
    """(title, passcode, errors)."""
    title = user_input.get(CONF_TITLE) or DEFAULT_TITLE
    passcode = user_input.get(CONF_PASSCODE, "").strip()
    errors = {}
    if passcode and len(passcode) < MIN_PASSCODE:
        errors[CONF_PASSCODE] = "passcode_short"
    return title, passcode, errors


class RainbirdPageConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add Rain Bird Page."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the page title and passcode, and create the entry."""
        title, passcode, errors = DEFAULT_TITLE, "", {}
        if user_input is not None:
            title, passcode, errors = _clean(user_input)
            if not errors:
                data = {CONF_TITLE: title}
                if passcode:
                    data[CONF_PASSCODE] = passcode
                return self.async_create_entry(title="Rain Bird Page", data=data)
        return self.async_show_form(
            step_id="user", data_schema=_schema(title, passcode), errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        """Return the options flow."""
        return RainbirdPageOptionsFlow()


class RainbirdPageOptionsFlow(OptionsFlow):
    """Change the page title or passcode later."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the title and passcode."""
        entry = self.config_entry
        title = entry.options.get(CONF_TITLE, entry.data.get(CONF_TITLE, DEFAULT_TITLE))
        passcode = entry.options.get(CONF_PASSCODE, entry.data.get(CONF_PASSCODE, ""))
        errors: dict[str, str] = {}
        if user_input is not None:
            title, passcode, errors = _clean(user_input)
            if not errors:
                return self.async_create_entry(
                    data={CONF_TITLE: title, CONF_PASSCODE: passcode}
                )
        return self.async_show_form(
            step_id="init", data_schema=_schema(title, passcode), errors=errors
        )
