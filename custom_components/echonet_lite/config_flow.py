"""Config flow for the HEMS Echonet Lite integration."""

from collections.abc import Mapping
import logging
from typing import TYPE_CHECKING, Any, override

from probatio import Optional, Required, Schema
from pyhems import check_interface

from homeassistant import config_entries
from homeassistant.components import network
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import CONF_INTERFACE, CONF_RAW_WRITE_ALLOWLIST, DEFAULT_INTERFACE, DOMAIN

if TYPE_CHECKING:
    from .runtime import EchonetLiteConfigEntry

_LOGGER = logging.getLogger(__name__)


class EchonetLiteConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for ECHONET Lite.

    ConfigFlow handles network interface selection only.
    """

    VERSION = 1
    MINOR_VERSION = 1

    @staticmethod
    @callback
    @override
    def async_get_options_flow(
        config_entry: EchonetLiteConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Manage raw property write permissions."""
        return EchonetLiteOptionsFlow()

    @override
    async def async_step_user(
        self, user_input: Mapping[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Handle the initial step (UI setup)."""
        return await self._async_handle_interface_step("user", user_input)

    async def async_step_reconfigure(
        self, user_input: Mapping[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Handle reconfiguration of the network interface."""
        return await self._async_handle_interface_step("reconfigure", user_input)

    async def _async_handle_interface_step(
        self, step_id: str, user_input: Mapping[str, Any] | None
    ) -> config_entries.ConfigFlowResult:
        """Handle interface selection for both user and reconfigure steps."""
        entry = self._get_reconfigure_entry() if step_id == "reconfigure" else None
        current_interface = (
            entry.data.get(CONF_INTERFACE, DEFAULT_INTERFACE)
            if entry
            else DEFAULT_INTERFACE
        )

        interface_options = await _async_get_interface_options(self.hass)
        # Ensure the currently configured interface is always present in the
        # dropdown so reconfigure cannot lose or invalidate the existing value.
        if not any(opt["value"] == current_interface for opt in interface_options):
            interface_options.append(
                SelectOptionDict(
                    value=current_interface,
                    label=f"Configured ({current_interface})",
                )
            )
        errors: dict[str, str] = {}

        if user_input is not None:
            # ``SelectSelector(mode=DROPDOWN)`` already restricts ``interface``
            # to one of ``interface_options``, so no further validation of the
            # value itself is needed; we only verify the multicast socket can
            # be opened on the selected interface.
            interface = user_input.get(CONF_INTERFACE, DEFAULT_INTERFACE)

            if error := await self._async_test_multicast(interface):
                errors["base"] = error
            else:
                return self._async_finish_interface_step(entry, interface)

        schema = Schema(
            {
                Optional(CONF_INTERFACE, default=current_interface): (
                    SelectSelector(
                        SelectSelectorConfig(
                            options=interface_options,
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    )
                ),
            }
        )
        return self.async_show_form(step_id=step_id, data_schema=schema, errors=errors)

    def _async_finish_interface_step(
        self,
        entry: config_entries.ConfigEntry | None,
        interface: str,
    ) -> config_entries.ConfigFlowResult:
        """Finish interface step with create or update."""
        if entry is None:
            return self.async_create_entry(
                title="HEMS", data={CONF_INTERFACE: interface}
            )
        # Update interface in data; preserve existing options
        return self.async_update_reload_and_abort(
            entry, data={CONF_INTERFACE: interface}
        )

    async def _async_test_multicast(self, interface: str) -> str | None:
        """Test multicast socket can be created. Returns error key or None."""
        try:
            await check_interface(interface)
        except OSError:
            return "cannot_connect"
        return None


class EchonetLiteOptionsFlow(config_entries.OptionsFlow):
    """Select the device and EPC pairs allowed for raw writes."""

    async def async_step_init(
        self, user_input: Mapping[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Edit the allowlist without reloading the runtime."""
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data={
                    **self.config_entry.options,
                    CONF_RAW_WRITE_ALLOWLIST: user_input[CONF_RAW_WRITE_ALLOWLIST],
                },
            )

        selected = self.config_entry.options.get(CONF_RAW_WRITE_ALLOWLIST, [])
        labels = {item: item for item in selected}
        if self.config_entry.state is config_entries.ConfigEntryState.LOADED:
            nodes = self.config_entry.runtime_data.coordinator.data
            registry = dr.async_get(self.hass)
            for device in dr.async_entries_for_config_entry(
                registry, self.config_entry.entry_id
            ):
                for domain, identifier in device.identifiers:
                    if domain != DOMAIN or (node := nodes.get(identifier)) is None:
                        continue
                    for epc in node.set_epcs:
                        key = f"{device.id}:{epc:02X}"
                        labels[key] = (
                            f"{device.name_by_user or device.name or device.id}"
                            f" - 0x{epc:02X}"
                        )

        schema = Schema(
            {
                Required(CONF_RAW_WRITE_ALLOWLIST, default=selected): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value=key, label=label)
                            for key, label in sorted(labels.items(), key=lambda x: x[1])
                        ],
                        multiple=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)


async def _async_get_interface_options(hass: HomeAssistant) -> list[SelectOptionDict]:
    """Build interface select options from network adapters."""
    options: list[SelectOptionDict] = [
        {"value": DEFAULT_INTERFACE, "label": f"Auto ({DEFAULT_INTERFACE})"}
    ]

    try:
        adapters = await network.async_get_adapters(hass)
        for adapter in adapters:
            if not adapter["enabled"]:
                continue
            name = adapter.get("name", "unknown")
            options.extend(
                {"value": address, "label": f"{name} ({address})"}
                for ipv4 in adapter.get("ipv4", [])
                if (address := ipv4.get("address")) and address != "127.0.0.1"
            )
    except OSError:
        _LOGGER.debug("Failed to enumerate network adapters")

    return options
