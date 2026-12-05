"""Config flow for apiMareeInfo."""

import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import (
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_NAME,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .apiMareeInfo import ListePorts
from .const import (
    DOMAIN,
    CONF_MAXHOURS,
    CONF_PROVIDER,
    CONF_ID,
    DEFAULT_PROVIDER,
)

_LOGGER = logging.getLogger(__name__)

CONF_PORT_SEARCH = "port_search"
CONF_PORT_SELECT = "port_select"


def _clean_name(name: str) -> str:
    """Return a display name without the unknown-country suffix."""
    return name.replace(" (Inconnu)", "").strip()


class ApiMareeInfoConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):  # type: ignore[call-arg]
    """Handle a config flow for apiMareeInfo."""

    VERSION = 1
    CONNECTION_CLASS = config_entries.CONN_CLASS_CLOUD_POLL

    def __init__(self):
        """Initialize."""
        self.data = {}
        self.ports = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Step 1: Ask user for a port name to search."""
        errors: dict[str, str] = {}
        if user_input is not None:
            search_term = user_input[CONF_PORT_SEARCH]
            session = async_get_clientsession(self.hass)
            api = ListePorts()

            try:
                found_ports = await api.getlisteport(search_term, session)
                if (
                    not found_ports
                    or "contenu" not in found_ports
                    or not found_ports["contenu"]
                ):
                    errors["base"] = "no_ports_found"
                else:
                    self.ports = {}
                    for port in found_ports["contenu"]:
                        label = port["nom"]
                        country = port.get("pays") or port.get("departement")
                        if country:
                            label = f"{label} ({country})"
                        if label in self.ports:
                            # Several beaches can share a name: keep both.
                            label = f"{label} #{port.get('id')}"
                        self.ports[label] = {
                            "lat": port["lat"],
                            "lon": port["lon"],
                            "id": port.get("id"),
                        }
                    return await self.async_step_select_port()
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Failed to search for ports")
                errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_PORT_SEARCH): str}),
            errors=errors,
        )

    async def async_step_select_port(self, user_input: dict[str, Any] | None = None):
        """Step 2: Show found ports and ask for final details."""
        errors: dict[str, str] = {}
        if user_input is not None:
            selected_port_name = user_input[CONF_PORT_SELECT]
            port_details = self.ports.get(selected_port_name)

            if port_details is None:
                # The flow state can be lost (restart, reload) between the form
                # and its submission. Ask for the search again instead of
                # raising a KeyError that HA reports as "Unknown error".
                return self.async_show_form(
                    step_id="user",
                    data_schema=vol.Schema({vol.Required(CONF_PORT_SEARCH): str}),
                    errors={"base": "no_ports_found"},
                )

            lat = port_details["lat"]
            lon = port_details["lon"]

            await self.async_set_unique_id(f"{DEFAULT_PROVIDER}-{lat}-{lon}")
            self._abort_if_unique_id_configured()

            default_name = _clean_name(selected_port_name)
            data = {
                CONF_PROVIDER: DEFAULT_PROVIDER,
                CONF_LATITUDE: lat,
                CONF_LONGITUDE: lon,
                CONF_ID: port_details.get("id"),
                CONF_NAME: user_input.get(CONF_NAME) or default_name,
                CONF_MAXHOURS: user_input[CONF_MAXHOURS],
            }

            return self.async_create_entry(
                title=data[CONF_NAME],
                data=data,
            )

        return self.async_show_form(
            step_id="select_port",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PORT_SELECT): vol.In(list(self.ports.keys())),
                    vol.Optional(CONF_NAME): str,
                    vol.Optional(CONF_MAXHOURS, default=6): int,
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Get the options flow for this handler."""
        return OptionsFlowHandler()


class OptionsFlowHandler(config_entries.OptionsFlow):
    """Handle an options flow for apiMareeInfo."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current_max_hours = self.config_entry.options.get(
            CONF_MAXHOURS, self.config_entry.data.get(CONF_MAXHOURS, 6)
        )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_MAXHOURS, default=current_max_hours): int,
                }
            ),
        )
