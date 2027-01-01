"""Cover platform for the HEMS Echonet Lite integration."""

from dataclasses import dataclass
from typing import Any, override

from pyhems import REGISTRY, DeviceClass, NodeState

from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntity,
    CoverEntityDescription,
    CoverEntityFeature,
    CoverServiceArgument,
)
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    DEDICATED_PLATFORM_REQUIRED_EPCS,
    DOMAIN,
    EPC_COVER_ANGLE,
    EPC_COVER_OPEN_CLOSE,
    EPC_COVER_OPEN_CLOSED_STATUS,
    EPC_COVER_POSITION,
    EPC_COVER_SELECTIVE_OPENING,
)
from .coordinator import EchonetLiteCoordinator
from .entity import EchonetLiteEntity, setup_dedicated_platform
from .prop import EnumProp, NumericProp
from .runtime import EchonetLiteConfigEntry

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class EchonetLiteCoverEntityDescription(CoverEntityDescription):
    """Description for an ECHONET Lite cover entity."""

    open_close_prop: EnumProp
    position_prop: NumericProp
    angle_prop: NumericProp | None
    selective_opening_prop: EnumProp
    status_prop: EnumProp


def _create_cover_description(
    class_code: int,
    device_class: CoverDeviceClass,
) -> EchonetLiteCoverEntityDescription:
    """Build a cover description from pyhems definitions."""
    return EchonetLiteCoverEntityDescription(
        key="cover",
        device_class=device_class,
        open_close_prop=EnumProp.from_registry(class_code, EPC_COVER_OPEN_CLOSE),
        position_prop=NumericProp.from_registry(class_code, EPC_COVER_POSITION),
        angle_prop=(
            NumericProp.from_registry(class_code, EPC_COVER_ANGLE)
            if any(
                entity.epc == EPC_COVER_ANGLE
                for entity in REGISTRY.entities[class_code]
            )
            else None
        ),
        selective_opening_prop=EnumProp.from_registry(
            class_code, EPC_COVER_SELECTIVE_OPENING
        ),
        status_prop=EnumProp.from_registry(class_code, EPC_COVER_OPEN_CLOSED_STATUS),
    )


_DESCRIPTIONS: dict[int, EchonetLiteCoverEntityDescription] = {
    DeviceClass.ELECTRIC_BLIND_SHADE: _create_cover_description(
        DeviceClass.ELECTRIC_BLIND_SHADE, CoverDeviceClass.BLIND
    ),
    DeviceClass.ELECTRIC_RAIN_DOOR: _create_cover_description(
        DeviceClass.ELECTRIC_RAIN_DOOR, CoverDeviceClass.SHUTTER
    ),
    DeviceClass.ELECTRIC_SHUTTER: _create_cover_description(
        DeviceClass.ELECTRIC_SHUTTER, CoverDeviceClass.SHUTTER
    ),
    DeviceClass.ELECTRIC_GATE: _create_cover_description(
        DeviceClass.ELECTRIC_GATE, CoverDeviceClass.GATE
    ),
    DeviceClass.ELECTRIC_WINDOW: _create_cover_description(
        DeviceClass.ELECTRIC_WINDOW, CoverDeviceClass.WINDOW
    ),
    DeviceClass.ELECTRIC_ENTRANCE_DOOR: _create_cover_description(
        DeviceClass.ELECTRIC_ENTRANCE_DOOR, CoverDeviceClass.DOOR
    ),
}


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: EchonetLiteConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ECHONET Lite cover entities from a config entry."""
    setup_dedicated_platform(
        entry,
        async_add_entities,
        Platform.COVER.value,
        _DESCRIPTIONS,
        EchonetLiteCover,
    )


def _tilt_deg_to_ha(deg: int) -> int:
    """Convert ECHONET blind angle (0-180 deg) to HA tilt position (0-100)."""
    return max(0, min(100, round(deg * 100 / 180)))


def _tilt_ha_to_deg(pos: int) -> int:
    """Convert HA tilt position (0-100) to ECHONET blind angle (0-180 deg)."""
    return max(0, min(180, round(pos * 180 / 100)))


class EchonetLiteCover(EchonetLiteEntity, CoverEntity):
    """Representation of an ECHONET Lite electric blind/shutter cover."""

    _attr_name = None
    _attr_open_tilt_position = 50
    _attr_closed_tilt_positions = [0, 100]
    entity_description: EchonetLiteCoverEntityDescription

    def __init__(
        self,
        coordinator: EchonetLiteCoordinator,
        node: NodeState,
        description: EchonetLiteCoverEntityDescription,
    ) -> None:
        """Initialize the cover entity."""
        super().__init__(coordinator, node)
        self.entity_description = description
        self._attr_unique_id = f"{node.device_key}-{description.key}"
        self._subscribed_epcs = DEDICATED_PLATFORM_REQUIRED_EPCS.get(
            node.eoj.class_code, frozenset()
        )

        # Build supported_features dynamically from the device's advertised
        # property map so devices that omit optional EPCs (position, tilt)
        # don't expose unsupported controls in the UI.
        features = CoverEntityFeature(0)
        if EPC_COVER_OPEN_CLOSE in node.set_epcs:
            features |= (
                CoverEntityFeature.OPEN
                | CoverEntityFeature.CLOSE
                | CoverEntityFeature.STOP
            )
        if {
            EPC_COVER_OPEN_CLOSE,
            EPC_COVER_POSITION,
            EPC_COVER_SELECTIVE_OPENING,
        } <= node.set_epcs:
            features |= CoverEntityFeature.SET_POSITION
        if description.angle_prop is not None and EPC_COVER_ANGLE in node.set_epcs:
            features |= (
                CoverEntityFeature.OPEN_TILT
                | CoverEntityFeature.CLOSE_TILT
                | CoverEntityFeature.SET_TILT_POSITION
            )
        self._attr_supported_features = features

    @property
    @override
    def current_cover_position(self) -> int | None:
        """Return the degree of opening, which may be a target while moving."""
        status = self.entity_description.status_prop.get(self._node)
        if status == "fully_closed":
            return 0
        if status == "fully_open":
            return 100
        position = self.entity_description.position_prop.get(self._node)
        if position is None:
            return None
        if position == 0:
            return (
                1
                if status
                in {"opening", "closing", "stopped_halfway", "intermediate_stop"}
                else None
            )
        return int(position)

    @property
    @override
    def current_cover_tilt_position(self) -> int | None:
        """Return the current tilt position (0-100) from EPC 0xE2 (0-180 deg)."""
        prop = self.entity_description.angle_prop
        if prop is None:
            return None
        deg = prop.get(self._node)
        return None if deg is None else _tilt_deg_to_ha(int(deg))

    @property
    @override
    def is_closed(self) -> bool | None:
        """Return True if the cover is fully closed.

        E1=0 is not fully closed, so only explicit status can establish closure.
        """
        if (status := self.entity_description.status_prop.get(self._node)) is not None:
            return status == "fully_closed"
        position = self.current_cover_position
        return False if position is not None and position > 0 else None

    @property
    @override
    def is_opening(self) -> bool | None:
        """Return True if the cover is currently moving towards open."""
        status = self.entity_description.status_prop.get(self._node)
        return None if status is None else status == "opening"

    @property
    @override
    def is_closing(self) -> bool | None:
        """Return True if the cover is currently moving towards closed."""
        status = self.entity_description.status_prop.get(self._node)
        return None if status is None else status == "closing"

    @override
    async def async_open_cover(self, **kwargs: Any) -> None:
        """Send the open command (EPC 0xE0 = 0x41)."""
        await self._send_prop(self.entity_description.open_close_prop, "open")

    @override
    async def async_close_cover(self, **kwargs: Any) -> None:
        """Send the close command (EPC 0xE0 = 0x42)."""
        await self._send_prop(self.entity_description.open_close_prop, "close")

    @override
    async def async_stop_cover(self, **kwargs: Any) -> None:
        """Send the stop command (EPC 0xE0 = 0x43)."""
        await self._send_prop(self.entity_description.open_close_prop, "stop")

    @override
    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Close fully or send the target and selective opening together."""
        position = max(0, min(100, int(kwargs[CoverServiceArgument.POSITION])))
        if position == 0:
            await self.async_close_cover()
            return
        try:
            properties = [
                self.entity_description.position_prop.make_property(float(position)),
                self.entity_description.selective_opening_prop.make_property(
                    "degree_of_opening"
                ),
            ]
        except ValueError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="invalid_property_value",
                translation_placeholders={"error": str(err)},
            ) from err
        await self._send_properties(properties)

    def _angle_prop(self) -> NumericProp:
        """Return the tilt property for a class that supports it."""
        prop = self.entity_description.angle_prop
        if prop is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="epc_not_writable",
                translation_placeholders={"epc_list": f"0x{EPC_COVER_ANGLE:02X}"},
            )
        return prop

    @override
    async def async_open_cover_tilt(self, **kwargs: Any) -> None:
        """Open the slats to 90 degrees."""
        await self._send_prop(self._angle_prop(), 90.0)

    @override
    async def async_close_cover_tilt(self, **kwargs: Any) -> None:
        """Close the slats fully (HA tilt 0 -> 0 deg)."""
        await self._send_prop(self._angle_prop(), 0.0)

    @override
    async def async_set_cover_tilt_position(self, **kwargs: Any) -> None:
        """Set the slat angle (EPC 0xE2 0-180 deg) from HA tilt 0-100."""
        deg = _tilt_ha_to_deg(int(kwargs[CoverServiceArgument.TILT_POSITION]))
        await self._send_prop(self._angle_prop(), float(deg))
