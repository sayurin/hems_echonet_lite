"""Lock platform for the HEMS Echonet Lite integration."""

from dataclasses import dataclass
from typing import Any, override

from pyhems import DeviceClass, EntityDefinition, NodeState

from homeassistant.components.lock import LockEntity, LockEntityDescription
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    DEDICATED_PLATFORM_REQUIRED_EPCS,
    EPC_LOCK_ALARM_STATUS,
    EPC_LOCK_SETTING_1,
)
from .coordinator import EchonetLiteCoordinator
from .entity import (
    EchonetLiteDescribedEntity,
    EchonetLiteEntity,
    EchonetLiteEntityDescription,
    build_platform_descriptions,
    setup_common_platform,
    setup_dedicated_platform,
)
from .prop import BinaryProp, EnumProp
from .runtime import EchonetLiteConfigEntry

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class EchonetLiteLockEntityDescription(LockEntityDescription):
    """Description for an ECHONET Lite lock entity."""

    lock_prop: BinaryProp
    alarm_prop: EnumProp


@dataclass(frozen=True, kw_only=True)
class EchonetLitePropertyLockEntityDescription(
    LockEntityDescription, EchonetLiteEntityDescription
):
    """Description of a single-EPC lock."""

    prop: BinaryProp

    @classmethod
    @override
    def build_from_entity_def(
        cls, class_code: int, entity_def: EntityDefinition
    ) -> EchonetLitePropertyLockEntityDescription:
        """Build a lock description from its property definition."""
        return cls(
            key=f"{entity_def.epc:02x}",
            prop=BinaryProp.from_entity_def(entity_def),
            **cls._common_kwargs(entity_def),
        )

    @override
    def should_create(self, node: NodeState) -> bool:
        """Require a readable lock state."""
        return self.epc in node.get_epcs and super().should_create(node)


_DESCRIPTIONS: dict[int, EchonetLiteLockEntityDescription] = {
    DeviceClass.ELECTRIC_LOCK: EchonetLiteLockEntityDescription(
        key="lock",
        translation_key="main_lock",
        lock_prop=BinaryProp.from_registry(
            DeviceClass.ELECTRIC_LOCK, EPC_LOCK_SETTING_1
        ),
        alarm_prop=EnumProp.from_registry(
            DeviceClass.ELECTRIC_LOCK, EPC_LOCK_ALARM_STATUS
        ),
    )
}
_PROPERTY_DESCRIPTIONS = build_platform_descriptions(
    Platform.LOCK, EchonetLitePropertyLockEntityDescription
)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: EchonetLiteConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up ECHONET Lite lock entities from a config entry."""
    setup_dedicated_platform(
        entry,
        async_add_entities,
        Platform.LOCK.value,
        _DESCRIPTIONS,
        EchonetLiteLock,
    )
    setup_common_platform(
        entry,
        async_add_entities,
        Platform.LOCK.value,
        _PROPERTY_DESCRIPTIONS,
        EchonetLitePropertyLock,
    )


class EchonetLiteLock(EchonetLiteEntity, LockEntity):
    """Representation of an ECHONET Lite electric lock."""

    entity_description: EchonetLiteLockEntityDescription

    def __init__(
        self,
        coordinator: EchonetLiteCoordinator,
        node: NodeState,
        description: EchonetLiteLockEntityDescription,
    ) -> None:
        """Initialize the lock entity."""
        super().__init__(coordinator, node)
        self.entity_description = description
        self._attr_unique_id = f"{node.device_key}-{description.key}"
        self._subscribed_epcs = DEDICATED_PLATFORM_REQUIRED_EPCS.get(
            node.eoj.class_code, frozenset()
        )
        self._has_alarm = EPC_LOCK_ALARM_STATUS in node.get_epcs

    @property
    @override
    def is_locked(self) -> bool | None:
        """Return the primary lock state."""
        return self.entity_description.lock_prop.get(self._node)

    @property
    @override
    def is_jammed(self) -> bool | None:
        """Return True when the device reports an alarm condition.

        The MRA defines 0x40 as the "normal" indicator and 0x41-0x44 as
        various alarm conditions (break-open, tampered, key-related etc.).
        We collapse all alarm values to ``is_jammed = True`` so HA users
        get a single actionable signal.
        """
        if not self._has_alarm:
            return None
        key = self.entity_description.alarm_prop.get(self._node)
        return None if key is None else key != "normal"

    @override
    async def async_lock(self, **kwargs: Any) -> None:
        """Lock the primary lock."""
        await self._send_prop(self.entity_description.lock_prop, True)

    @override
    async def async_unlock(self, **kwargs: Any) -> None:
        """Unlock the device by writing the primary lock EPC only."""
        await self._send_prop(self.entity_description.lock_prop, False)


class EchonetLitePropertyLock(
    EchonetLiteDescribedEntity[EchonetLitePropertyLockEntityDescription], LockEntity
):
    """A lock controlled by one ECHONET Lite property."""

    @property
    @override
    def is_locked(self) -> bool | None:
        """Return the lock state."""
        return self.description.prop.get(self._node)

    @override
    async def async_lock(self, **kwargs: Any) -> None:
        """Lock the device."""
        await self._send_prop(self.description.prop, True)

    @override
    async def async_unlock(self, **kwargs: Any) -> None:
        """Unlock the device."""
        await self._send_prop(self.description.prop, False)
