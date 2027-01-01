"""Climate platform for the HEMS Echonet Lite integration."""

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, override

from homeassistant.components.climate import (
    SWING_BOTH,
    SWING_HORIZONTAL,
    SWING_OFF,
    SWING_VERTICAL,
    ClimateEntity,
    ClimateEntityDescription,
    ClimateEntityFeature,
    ClimateServiceArgument,
    HVACAction,
    HVACMode,
)
from homeassistant.const import Platform, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from pyhems import ESV, DeviceClass, NodeState, Property

from .const import (
    DEDICATED_PLATFORM_REQUIRED_EPCS,
    DOMAIN,
    EPC_FAN_SPEED,
    EPC_OPERATION_MODE,
    EPC_OPERATION_STATUS,
    EPC_ROOM_HUMIDITY,
    EPC_ROOM_TEMPERATURE,
    EPC_SPECIAL_STATE,
    EPC_SWING_AIR_FLOW,
    EPC_TARGET_TEMPERATURE,
)
from .coordinator import EchonetLiteCoordinator
from .entity import EchonetLiteEntity, setup_dedicated_platform
from .prop import BinaryProp, EnumProp, NumericProp
from .runtime import EchonetLiteConfigEntry

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

_SUPPORTED_HVAC_MODES: list[HVACMode] = [
    HVACMode.OFF,
    HVACMode.AUTO,
    HVACMode.COOL,
    HVACMode.HEAT,
    HVACMode.DRY,
    HVACMode.FAN_ONLY,
]

# Mapping between HA ``HVACMode`` and ECHONET Lite operation mode (EPC 0xB0).
#
# ECHONET Lite models operation status (0x80 = ON/OFF) and operation mode
# (0xB0) as independent axes. Value 0xB0 = 0x40 (pyhems key ``"other"``) is
# used by some appliances as a persistent, vendor-defined mode (internal
# clean, coil drying, air purification, etc.) that has no direct equivalent
# in Home Assistant's ``HVACMode`` enum. We map it to ``HVACMode.FAN_ONLY``
# + ``HVACAction.IDLE`` so that:
#   - ``hvac_mode`` stays a valid enum value (avoids a chronically
#     "unknown" entity on devices that sit in "other" for long periods);
#   - "circulation" (0x45, fan-only) remains distinguishable because it
#     maps to ``HVACAction.FAN`` while "other" maps to ``HVACAction.IDLE``.
# "other" is not written back by this integration; ``async_set_hvac_mode``
# only writes values present in ``_HA_TO_PYHEMS_MODE``.
_HA_TO_PYHEMS_MODE: dict[HVACMode, str] = {
    HVACMode.AUTO: "auto",
    HVACMode.COOL: "cooling",
    HVACMode.HEAT: "heating",
    HVACMode.DRY: "dehumidification",
    HVACMode.FAN_ONLY: "circulation",
}

# pyhems key (from EnumCodec) → HA mode. Covers "other" (0x40) read-only mode.
_PYHEMS_TO_HA_MODE: dict[str, HVACMode] = {
    "other": HVACMode.FAN_ONLY,  # vendor-defined; see comment above
    "auto": HVACMode.AUTO,
    "cooling": HVACMode.COOL,
    "heating": HVACMode.HEAT,
    "dehumidification": HVACMode.DRY,
    "circulation": HVACMode.FAN_ONLY,
}

# pyhems key → HA action for EPC 0xB0 (operation mode).
_PYHEMS_TO_HA_ACTION: dict[str, HVACAction | None] = {
    "other": HVACAction.IDLE,  # distinguishes from "circulation" (FAN)
    "auto": None,  # see _infer_auto_action()
    "cooling": HVACAction.COOLING,
    "heating": HVACAction.HEATING,
    "dehumidification": HVACAction.DRYING,
    "circulation": HVACAction.FAN,
}

# pyhems key → HA action for EPC 0xAA (special state).
_PYHEMS_SPECIAL_STATE_TO_ACTION: dict[str, HVACAction | None] = {
    "normal": None,  # falls through to operation mode logic
    "defrosting": HVACAction.DEFROSTING,
    "preheating": HVACAction.PREHEATING,
    "heat_removal": HVACAction.IDLE,  # heat removal
}

# Swing mode mapping (0xA3 Swing direction setting).
# Home Assistant exposes standard swing constants, while pyhems exposes the
# protocol-defined enum keys from the registry.
_HA_TO_PYHEMS_SWING: dict[str, str] = {
    SWING_OFF: "off",
    SWING_VERTICAL: "vertical",
    SWING_HORIZONTAL: "horizontal",
    SWING_BOTH: "vertical_and_horizontal",
}
_PYHEMS_TO_HA_SWING: dict[str, str] = {
    "off": SWING_OFF,
    "vertical": SWING_VERTICAL,
    "horizontal": SWING_HORIZONTAL,
    "vertical_and_horizontal": SWING_BOTH,
}


# Standard ECHONET Lite EPCs for independent axis controls. A1 and A3
# encode a pair of axes, not separate independent registers.
_AUTO_MODE_EPC = 0xA1
_VERTICAL_POSITION_EPC = 0xA4
_HORIZONTAL_POSITION_EPC = 0xA5
_AXIS_EPCS = frozenset(
    {
        _AUTO_MODE_EPC,
        EPC_SWING_AIR_FLOW,
        _VERTICAL_POSITION_EPC,
        _HORIZONTAL_POSITION_EPC,
    }
)
_AUTO_BITS = {b"\x42": 0, b"\x43": 1, b"\x44": 2, b"\x41": 3}
_SWING_BITS = {b"\x31": 0, b"\x41": 1, b"\x42": 2, b"\x43": 3}
_AUTO_RAW = {v: k for k, v in _AUTO_BITS.items()}
_SWING_RAW = {v: k for k, v in _SWING_BITS.items()}


def _axis_mode(
    auto_bits: int, swing_bits: int, axis: int, position: str | None
) -> str | None:
    if swing_bits & axis:
        return "swing"
    if auto_bits & axis:
        return "auto"
    return position


def _axis_update(
    auto_bits: int, swing_bits: int, axis: int, mode: str
) -> tuple[int, int]:
    """Change one axis without touching the other axis' flags."""
    return (
        (auto_bits & ~axis) | (axis if mode == "auto" else 0),
        (swing_bits & ~axis) | (axis if mode == "swing" else 0),
    )


@dataclass(frozen=True, kw_only=True)
class EchonetLiteClimateEntityDescription(ClimateEntityDescription):
    """Climate description scoped to an ECHONET Lite class code.

    pyhems definitions are protocol-level metadata shared across all devices
    of a given class code (e.g. every 0x0130 Home Air Conditioner exposes the
    same 0xB3 target-temperature range and format). We therefore build one
    description per class code at ``async_setup_entry`` time and share it
    across every room/instance discovered on the network, rather than
    regenerating codecs inside each entity's ``__init__``.
    """

    op_status: BinaryProp
    op_mode_prop: EnumProp
    special_state_prop: EnumProp
    target_temp_prop: NumericProp
    room_temp_prop: NumericProp
    humidity_prop: NumericProp
    fan_mode_prop: EnumProp
    swing_mode_prop: EnumProp


_DESCRIPTIONS: dict[int, EchonetLiteClimateEntityDescription] = {
    DeviceClass.HOME_AIR_CONDITIONER: EchonetLiteClimateEntityDescription(
        key="climate",
        op_status=BinaryProp.from_registry(
            DeviceClass.HOME_AIR_CONDITIONER, EPC_OPERATION_STATUS
        ),
        op_mode_prop=EnumProp.from_registry(
            DeviceClass.HOME_AIR_CONDITIONER, EPC_OPERATION_MODE
        ),
        special_state_prop=EnumProp.from_registry(
            DeviceClass.HOME_AIR_CONDITIONER, EPC_SPECIAL_STATE
        ),
        target_temp_prop=NumericProp.from_registry(
            DeviceClass.HOME_AIR_CONDITIONER, EPC_TARGET_TEMPERATURE
        ),
        room_temp_prop=NumericProp.from_registry(
            DeviceClass.HOME_AIR_CONDITIONER, EPC_ROOM_TEMPERATURE
        ),
        humidity_prop=NumericProp.from_registry(
            DeviceClass.HOME_AIR_CONDITIONER, EPC_ROOM_HUMIDITY
        ),
        fan_mode_prop=EnumProp.from_registry(
            DeviceClass.HOME_AIR_CONDITIONER, EPC_FAN_SPEED
        ),
        swing_mode_prop=EnumProp.from_registry(
            DeviceClass.HOME_AIR_CONDITIONER, EPC_SWING_AIR_FLOW
        ),
    )
}


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: EchonetLiteConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ECHONET Lite climate entities from a config entry."""
    setup_dedicated_platform(
        entry,
        async_add_entities,
        Platform.CLIMATE.value,
        _DESCRIPTIONS,
        EchonetLiteClimate,
    )


class EchonetLiteClimate(EchonetLiteEntity, ClimateEntity):
    """Representation of an ECHONET Lite HVAC device.

    This implementation uses a property caching pattern via async_update() to
    efficiently manage the many climate entity properties. Instead of calling
    _get_property() separately for each property getter (hvac_mode, target_temperature,
    fan_mode, etc.).

    This approach provides several benefits:
    - Reduces multiple property lookups to a single batch operation per update cycle
    - Ensures consistency across all properties within a single update cycle
    - Aligns with Home Assistant's recommended entity update patterns
    - Simplifies property getters (no complex logic, just return cached values)
    """

    entity_description: EchonetLiteClimateEntityDescription
    _attr_name = None
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_translation_key = "climate"
    _attr_hvac_modes = _SUPPORTED_HVAC_MODES

    def __init__(
        self,
        coordinator: EchonetLiteCoordinator,
        node: NodeState,
        description: EchonetLiteClimateEntityDescription,
    ) -> None:
        """Initialize an ECHONET Lite climate entity."""
        super().__init__(coordinator, node)
        self.entity_description = description
        self._attr_unique_id = f"{node.device_key}-{description.key}"
        self._subscribed_epcs = DEDICATED_PLATFORM_REQUIRED_EPCS.get(
            node.eoj.class_code, frozenset()
        )
        if description.target_temp_prop.min_value is not None:
            self._attr_min_temp = description.target_temp_prop.min_value
        if description.target_temp_prop.max_value is not None:
            self._attr_max_temp = description.target_temp_prop.max_value
        self._attr_target_temperature_step = description.target_temp_prop.step
        self._attr_precision = description.target_temp_prop.precision
        features = ClimateEntityFeature(0)
        swing_modes: list[str] | None = None
        if EPC_TARGET_TEMPERATURE in node.set_epcs:
            features |= ClimateEntityFeature.TARGET_TEMPERATURE
        if EPC_FAN_SPEED in node.set_epcs:
            features |= ClimateEntityFeature.FAN_MODE
            self._attr_fan_modes = description.fan_mode_prop.options
        if EPC_SWING_AIR_FLOW in node.set_epcs:
            features |= ClimateEntityFeature.SWING_MODE
            swing_modes = list(_HA_TO_PYHEMS_SWING)
        # Only offer split axes if all four standard properties are readable and writable.
        self._split_axes = _AXIS_EPCS <= node.set_epcs and _AXIS_EPCS <= node.get_epcs
        self._axis_lock = asyncio.Lock()
        if self._split_axes:
            self._vertical_position = EnumProp.from_registry(
                node.eoj.class_code, _VERTICAL_POSITION_EPC
            )
            self._horizontal_position = EnumProp.from_registry(
                node.eoj.class_code, _HORIZONTAL_POSITION_EPC
            )
            self._subscribed_epcs |= _AXIS_EPCS
            features |= (
                ClimateEntityFeature.SWING_MODE
                | ClimateEntityFeature.SWING_HORIZONTAL_MODE
            )
            swing_modes = ["auto", *self._vertical_position.options, "swing"]
            self._attr_swing_horizontal_modes = [
                "auto",
                *(
                    mode
                    for mode in ("l", "lc", "c", "rc", "r", "l_r")
                    if mode in self._horizontal_position.options
                ),
                "swing",
            ]
        if EPC_OPERATION_STATUS in node.set_epcs:
            features |= ClimateEntityFeature.TURN_ON
            features |= ClimateEntityFeature.TURN_OFF
        self._attr_supported_features = features
        self._attr_swing_modes = swing_modes

    @property
    @override
    def hvac_mode(self) -> HVACMode | None:
        """Return the current HVAC mode."""
        if (status := self._operation_status()) is None:
            return None
        if not status:
            return HVACMode.OFF
        key = self.entity_description.op_mode_prop.get(self._node)
        return _PYHEMS_TO_HA_MODE.get(key) if key is not None else None

    def _operation_status(self) -> bool | None:
        """Return decoded operation status (True=on, False=off, None=unknown)."""
        return self.entity_description.op_status.get(self._node)

    @property
    @override
    def hvac_action(self) -> HVACAction | None:
        """Return the current HVAC action."""
        special_key = self.entity_description.special_state_prop.get(self._node)
        if special_key is not None and special_key in _PYHEMS_SPECIAL_STATE_TO_ACTION:
            if (action := _PYHEMS_SPECIAL_STATE_TO_ACTION[special_key]) is not None:
                return action
        if (status := self._operation_status()) is None:
            return None
        if not status:
            return HVACAction.OFF
        if (mode_key := self.entity_description.op_mode_prop.get(self._node)) is None:
            return None
        if mode_key not in _PYHEMS_TO_HA_ACTION:
            return None
        action = _PYHEMS_TO_HA_ACTION[mode_key]
        return action if action is not None else self._infer_auto_action()

    @property
    @override
    def fan_mode(self) -> str | None:
        """Return the current fan mode."""
        return self.entity_description.fan_mode_prop.get(self._node)

    @property
    @override
    def swing_mode(self) -> str | None:
        """Return the current swing mode based on vertical/horizontal settings."""
        if self._split_axes:
            return self._get_axis_mode(1)
        key = self.entity_description.swing_mode_prop.get(self._node)
        return _PYHEMS_TO_HA_SWING.get(key) if key is not None else None

    def _axis_bits(self) -> tuple[int, int] | None:
        auto = _AUTO_BITS.get(self._node.properties.get(_AUTO_MODE_EPC))
        swing = _SWING_BITS.get(self._node.properties.get(EPC_SWING_AIR_FLOW))
        return (auto, swing) if auto is not None and swing is not None else None

    def _get_axis_mode(self, axis: int) -> str | None:
        bits = self._axis_bits()
        if bits is None:
            return None
        prop = self._vertical_position if axis == 1 else self._horizontal_position
        return _axis_mode(*bits, axis, prop.get(self._node))

    @property
    @override
    def swing_horizontal_mode(self) -> str | None:
        """Return the standard horizontal mode, if independently exposed."""
        return self._get_axis_mode(2) if self._split_axes else None

    @property
    @override
    def swing_horizontal_modes(self) -> list[str] | None:
        """Expose common positions, plus an active advanced setting if needed."""
        if not self._split_axes:
            return None
        modes = list(self._attr_swing_horizontal_modes)
        current = self.swing_horizontal_mode
        if current is not None and current not in modes:
            modes.insert(-1, current)
        return modes

    async def _read_axis_flags(self) -> dict[int, bytes]:
        """Get a fresh snapshot; accepted SET values are only cached requests."""
        response = await self.coordinator.device_manager.poll_device(
            self._node.device_key, sorted(_AXIS_EPCS), request_timeout=3.0
        )
        if response is None or response.esv != ESV.GET_RES:
            raise HomeAssistantError("Could not read the current airflow settings")
        values = {prop.epc: prop.edt for prop in response.properties}
        if (
            _AUTO_BITS.get(values.get(_AUTO_MODE_EPC)) is None
            or _SWING_BITS.get(values.get(EPC_SWING_AIR_FLOW)) is None
            or not _AXIS_EPCS <= values.keys()
        ):
            raise HomeAssistantError("Device did not return all airflow settings")
        return values

    async def _set_axis_mode(self, axis: int, mode: str) -> None:
        prop = self._vertical_position if axis == 1 else self._horizontal_position
        opposite_prop = (
            self._horizontal_position if axis == 1 else self._vertical_position
        )
        if mode not in ("auto", "swing") and mode not in prop.options:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unsupported_value",
                translation_placeholders={"value": mode},
            )
        async with self._axis_lock:
            before = await self._read_axis_flags()
            auto = _AUTO_BITS[before[_AUTO_MODE_EPC]]
            swing = _SWING_BITS[before[EPC_SWING_AIR_FLOW]]
            next_auto, next_swing = _axis_update(auto, swing, axis, mode)
            desired = {
                _AUTO_MODE_EPC: _AUTO_RAW[next_auto],
                EPC_SWING_AIR_FLOW: _SWING_RAW[next_swing],
            }
            if mode not in ("auto", "swing"):
                desired[prop.epc] = prop.make_property(mode).edt
            opposite = 3 ^ axis
            if not ((auto | swing) & opposite):
                if opposite_prop.codec.decode(before[opposite_prop.epc]) is None:
                    raise HomeAssistantError(
                        "Could not determine the opposite airflow position"
                    )
                desired[opposite_prop.epc] = before[opposite_prop.epc]
            # Write only changed settings. Read back both axes after SET, as
            # some devices reset automatic control while changing swing.
            changes = [
                Property(epc=epc, edt=edt)
                for epc, edt in desired.items()
                if before[epc] != edt
            ]
            if not changes:
                return
            await self._send_properties(changes)
            actual = await self._read_axis_flags()
            # One bounded reconciliation, not a retry loop. Reapply only
            # unexpected changes, with fixed positions before movement flags.
            repair = [
                Property(epc=epc, edt=desired[epc])
                for epc in (
                    prop.epc,
                    opposite_prop.epc,
                    EPC_SWING_AIR_FLOW,
                    _AUTO_MODE_EPC,
                )
                if epc in desired and actual[epc] != desired[epc]
            ]
            if repair:
                await self._send_properties(repair)
                actual = await self._read_axis_flags()
            if any(actual[epc] != edt for epc, edt in desired.items()):
                raise HomeAssistantError(
                    "The device did not retain the requested airflow settings"
                )

    @override
    async def async_set_swing_horizontal_mode(self, swing_horizontal_mode: str) -> None:
        if not self._split_axes:
            raise ServiceValidationError(
                "Independent horizontal airflow is not supported"
            )
        await self._set_axis_mode(2, swing_horizontal_mode)

    @property
    @override
    def native_current_temperature(self) -> float | None:
        """Return the measured indoor temperature."""
        value = self.entity_description.room_temp_prop.get(self._node)
        return float(value) if value is not None else None

    @property
    @override
    def current_humidity(self) -> float | None:
        """Return the measured indoor relative humidity."""
        value = self.entity_description.humidity_prop.get(self._node)
        return float(value) if value is not None else None

    @property
    @override
    def native_target_temperature(self) -> float | None:
        """Return the currently configured setpoint."""
        value = self.entity_description.target_temp_prop.get(self._node)
        return float(value) if value is not None else None

    @override
    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set the requested HVAC mode."""
        _LOGGER.debug(
            "async_set_hvac_mode: Requested mode=%s, current mode=%s",
            hvac_mode,
            self.hvac_mode,
        )
        if hvac_mode == HVACMode.OFF:
            await self.async_turn_off()
            return

        pyhems_mode = _HA_TO_PYHEMS_MODE.get(hvac_mode)
        if pyhems_mode is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unsupported_value",
                translation_placeholders={"value": str(hvac_mode)},
            )
        await self._send_properties(
            [
                self.entity_description.op_mode_prop.make_property(pyhems_mode),
                self.entity_description.op_status.make_property(True),
            ]
        )

    @override
    async def async_turn_on(self) -> None:
        """Turn on the climate device."""
        await self._send_prop(self.entity_description.op_status, True)

    @override
    async def async_turn_off(self) -> None:
        """Turn off the climate device."""
        await self._send_prop(self.entity_description.op_status, False)

    @override
    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the target temperature for the current mode."""
        if (temperature := kwargs.get(ClimateServiceArgument.TEMPERATURE)) is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="target_temperature_required",
            )
        clamped = min(max(float(temperature), self._attr_min_temp), self._attr_max_temp)
        await self._send_prop(self.entity_description.target_temp_prop, clamped)

    @override
    async def async_set_fan_mode(self, fan_mode: str) -> None:
        """Set the fan mode."""
        if fan_mode not in self.entity_description.fan_mode_prop.options:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unsupported_value",
                translation_placeholders={"value": fan_mode},
            )
        await self._send_prop(self.entity_description.fan_mode_prop, fan_mode)

    @override
    async def async_set_swing_mode(self, swing_mode: str) -> None:
        """Set the swing mode."""
        if self._split_axes:
            await self._set_axis_mode(1, swing_mode)
            return
        pyhems_key = _HA_TO_PYHEMS_SWING.get(swing_mode)
        if pyhems_key is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unsupported_value",
                translation_placeholders={"value": swing_mode},
            )
        await self._send_prop(self.entity_description.swing_mode_prop, pyhems_key)

    def _infer_auto_action(self) -> HVACAction:
        """Infer HVAC action for AUTO mode from temperatures.

        Kept for devices that cannot report whether they are cooling or
        heating while in AUTO mode.
        """
        target = self.native_target_temperature
        current = self.native_current_temperature
        if target is None or current is None:
            return HVACAction.IDLE
        if target <= current:
            return HVACAction.COOLING
        return HVACAction.HEATING
