"""On-demand raw property actions."""

import re
from typing import cast

import probatio
from pyhems import ESV, NodeState, Property, RequestPriority

from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, service

from .const import CONF_RAW_WRITE_ALLOWLIST, DOMAIN
from .runtime import EchonetLiteConfigEntry

_EPC = "epc"
_EDT = "edt"
_TIMEOUT = 5.0
_EDT_PATTERN = re.compile(r"[0-9a-fA-F]{2}(?:[ \t\r\n\f\v]+[0-9a-fA-F]{2})*\Z")
_COMMON_FIELDS = {
    probatio.Required(ATTR_DEVICE_ID): cv.string,
    probatio.Required(_EPC): probatio.All(int, probatio.Range(min=128, max=255)),
}


def _parse_edt(value: str) -> bytes:
    if not _EDT_PATTERN.fullmatch(value) or len(value.split()) > 255:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="invalid_raw_edt"
        )
    return bytes.fromhex(value)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register property actions."""

    def resolve(call: ServiceCall) -> tuple[EchonetLiteConfigEntry, NodeState, int]:
        device, untyped_entry = service.async_get_device_and_config_entry(
            hass, DOMAIN, call.data[ATTR_DEVICE_ID]
        )
        entry = cast(EchonetLiteConfigEntry, untyped_entry)
        nodes = entry.runtime_data.coordinator.device_manager.data
        matching = [
            nodes[identifier]
            for domain, identifier in device.identifiers
            if domain == DOMAIN and identifier in nodes
        ]
        if len(matching) != 1:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="raw_device_unavailable"
            )
        return entry, matching[0], call.data[_EPC]

    async def get_property(call: ServiceCall) -> ServiceResponse:
        entry, node, epc = resolve(call)
        if epc not in node.get_epcs:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="raw_epc_not_readable"
            )
        response = await entry.runtime_data.client.request_get(
            node.node_id,
            node.eoj,
            [epc],
            request_timeout=_TIMEOUT,
            priority=RequestPriority.SETUP,
        )
        if response is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="raw_get_unanswered"
            )
        if response.esv != ESV.GET_RES:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="raw_get_rejected"
            )
        properties = [prop for prop in response.properties if prop.epc == epc]
        if len(properties) != 1:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="raw_get_missing"
            )
        return {"edt": properties[0].edt.hex(" ")}

    async def set_property(call: ServiceCall) -> None:
        entry, node, epc = resolve(call)
        if f"{call.data[ATTR_DEVICE_ID]}:{epc:02X}" not in entry.options.get(
            CONF_RAW_WRITE_ALLOWLIST, []
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="raw_write_not_allowed"
            )
        if epc not in node.set_epcs:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="epc_not_writable",
                translation_placeholders={"epc_list": f"0x{epc:02X}"},
            )
        edt = _parse_edt(call.data[_EDT])
        result = await entry.runtime_data.coordinator.device_manager.set_properties(
            node_id=node.node_id,
            deoj=node.eoj,
            properties=[Property(epc=epc, edt=edt)],
        )
        if not result.sent:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="target_node_unknown"
            )
        if epc in result.rejected_epcs:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="raw_set_rejected"
            )
        if epc not in result.accepted_epcs:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="raw_set_unanswered"
            )

    service.async_register_admin_service(
        hass,
        DOMAIN,
        "get_property",
        get_property,
        schema=probatio.Schema(_COMMON_FIELDS),
        supports_response=SupportsResponse.ONLY,
    )
    service.async_register_admin_service(
        hass,
        DOMAIN,
        "set_property",
        set_property,
        schema=probatio.Schema({**_COMMON_FIELDS, probatio.Required(_EDT): cv.string}),
    )
