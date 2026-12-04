"""Offline tests for the HACS lock platform."""

from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.exceptions import HomeAssistantError
from pyhems import EOJ, ESV, DeviceClass, NodeState, SetRequestResult

from custom_components.echonet_lite.lock import (
    _DESCRIPTIONS,
    _PROPERTY_DESCRIPTIONS,
    EchonetLiteLock,
    EchonetLitePropertyLock,
)

LOCK_EPCS = [
    (0x0260, 0xE5),
    (0x0261, 0xE5),
    (0x0263, 0xE5),
    (0x0264, 0xE5),
    (0x0265, 0xE5),
    (0x026F, 0xE1),
]


def make_node(
    class_code: int,
    properties: dict[int, bytes],
    get_epcs: frozenset[int],
    set_epcs: frozenset[int],
) -> NodeState:
    """Create a node without starting Home Assistant."""
    return NodeState(
        eoj=EOJ((class_code << 8) | 1),
        properties=properties,
        node_id="test",
        manufacturer_code=0,
        get_epcs=get_epcs,
        set_epcs=set_epcs,
        inf_epcs=frozenset(),
        poll_epcs=frozenset(),
        fast_poll_epcs=frozenset(),
        product_code=None,
        serial_number=None,
    )


@pytest.mark.parametrize(("class_code", "epc"), LOCK_EPCS)
@pytest.mark.parametrize(
    ("initial", "locked", "expected_write"),
    [(b"\x41", True, b"\x42"), (b"\x42", False, b"\x41")],
)
async def test_property_lock(
    class_code: int, epc: int, initial: bytes, locked: bool, expected_write: bytes
) -> None:
    """Each property lock reads and writes only its own EPC."""
    node = make_node(class_code, {epc: initial}, frozenset({epc}), frozenset({epc}))
    description = next(d for d in _PROPERTY_DESCRIPTIONS[class_code] if d.epc == epc)
    assert description.should_create(node)
    coordinator = Mock()
    coordinator.device_info_cache = {}
    coordinator.device_manager.set_properties = AsyncMock(
        return_value=SetRequestResult(
            sent=True,
            response_esv=ESV.SET_RES,
            accepted_epcs=frozenset({epc}),
            rejected_epcs=frozenset(),
            unanswered_epcs=frozenset(),
        )
    )
    lock = EchonetLitePropertyLock(coordinator, node, description)
    assert lock.is_locked is locked
    if locked:
        await lock.async_unlock()
    else:
        await lock.async_lock()
    request = coordinator.device_manager.set_properties.await_args.kwargs
    assert [(prop.epc, prop.edt) for prop in request["properties"]] == [
        (epc, expected_write)
    ]


def test_main_and_sub_lock_are_independent() -> None:
    """A sub-lock state does not change the main lock state or subscription."""
    node = make_node(
        DeviceClass.ELECTRIC_LOCK,
        {0xE0: b"\x41", 0xE1: b"\x42"},
        frozenset({0xE0, 0xE1}),
        frozenset({0xE0, 0xE1}),
    )
    coordinator = Mock()
    coordinator.device_info_cache = {}
    main = EchonetLiteLock(coordinator, node, _DESCRIPTIONS[DeviceClass.ELECTRIC_LOCK])
    description = _PROPERTY_DESCRIPTIONS[DeviceClass.ELECTRIC_LOCK][0]
    sub = EchonetLitePropertyLock(coordinator, node, description)
    assert main.is_locked is True
    assert sub.is_locked is False
    assert 0xE1 not in main._subscribed_epcs
    assert sub._subscribed_epcs == frozenset({0xE1})


async def test_property_lock_requires_get_and_rejects_read_only_writes() -> None:
    """SET-only locks are omitted and GET-only locks reject control."""
    epc = 0xE1
    description = _PROPERTY_DESCRIPTIONS[DeviceClass.ELECTRIC_LOCK][0]
    set_only = make_node(DeviceClass.ELECTRIC_LOCK, {}, frozenset(), frozenset({epc}))
    assert not description.should_create(set_only)
    get_only = make_node(
        DeviceClass.ELECTRIC_LOCK, {epc: b"\x41"}, frozenset({epc}), frozenset()
    )
    assert description.should_create(get_only)
    coordinator = Mock()
    coordinator.device_info_cache = {}
    lock = EchonetLitePropertyLock(coordinator, get_only, description)
    with pytest.raises(HomeAssistantError):
        await lock.async_unlock()
