"""Offline tests for the HACS cover platform."""

from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntityFeature,
    CoverServiceArgument,
)
from homeassistant.exceptions import HomeAssistantError
from pyhems import EOJ, ESV, DeviceClass, NodeState, SetRequestResult

from custom_components.echonet_lite.cover import _DESCRIPTIONS, EchonetLiteCover


def make_cover(
    class_code: int,
    *,
    properties: dict[int, bytes] | None = None,
    set_epcs: frozenset[int] = frozenset(),
) -> EchonetLiteCover:
    """Create a cover without starting Home Assistant."""
    node = NodeState(
        eoj=EOJ((class_code << 8) | 1),
        properties=properties or {},
        node_id="test",
        manufacturer_code=0,
        get_epcs=frozenset(),
        set_epcs=set_epcs,
        inf_epcs=frozenset(),
        poll_epcs=frozenset(),
        fast_poll_epcs=frozenset(),
        product_code=None,
        serial_number=None,
    )
    coordinator = Mock()
    coordinator.device_info_cache = {}
    return EchonetLiteCover(coordinator, node, _DESCRIPTIONS[class_code])


@pytest.mark.parametrize(
    ("class_code", "device_class"),
    [
        (DeviceClass.ELECTRIC_BLIND_SHADE, CoverDeviceClass.BLIND),
        (DeviceClass.ELECTRIC_SHUTTER, CoverDeviceClass.SHUTTER),
        (DeviceClass.ELECTRIC_RAIN_DOOR, CoverDeviceClass.SHUTTER),
        (DeviceClass.ELECTRIC_GATE, CoverDeviceClass.GATE),
        (DeviceClass.ELECTRIC_WINDOW, CoverDeviceClass.WINDOW),
        (DeviceClass.ELECTRIC_ENTRANCE_DOOR, CoverDeviceClass.DOOR),
    ],
)
def test_cover_classes_and_position_features(
    class_code: int, device_class: CoverDeviceClass
) -> None:
    """All cover classes require the three writable EPCs for positioning."""
    cover = make_cover(class_code, set_epcs=frozenset({0xE0, 0xE1, 0xE9}))
    assert cover.device_class == device_class
    assert cover.supported_features & CoverEntityFeature.SET_POSITION
    cover = make_cover(class_code, set_epcs=frozenset({0xE0, 0xE1}))
    assert not cover.supported_features & CoverEntityFeature.SET_POSITION


@pytest.mark.parametrize(
    ("status", "position", "expected_position", "closed"),
    [
        (b"\x42", b"\x32", 0, True),
        (b"\x41", b"\x00", 100, False),
        (b"\x45", b"\x00", 1, False),
        (None, b"\x00", None, None),
        (None, b"\x32", 50, False),
    ],
)
def test_cover_position(
    status: bytes | None,
    position: bytes,
    expected_position: int | None,
    closed: bool | None,
) -> None:
    """Explicit status wins and E1 zero never implies fully closed."""
    properties = {0xE1: position}
    if status is not None:
        properties[0xEA] = status
    cover = make_cover(DeviceClass.ELECTRIC_BLIND_SHADE, properties=properties)
    assert cover.current_cover_position == expected_position
    assert cover.is_closed is closed


async def test_position_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nonzero position sends both EPCs together; zero requests full closure."""
    cover = make_cover(DeviceClass.ELECTRIC_GATE)
    send = AsyncMock()
    monkeypatch.setattr(cover, "_send_properties", send)
    await cover.async_set_cover_position(**{CoverServiceArgument.POSITION: 35})
    send.assert_awaited_once()
    props = send.await_args.args[0]
    assert [(prop.epc, prop.edt) for prop in props] == [
        (0xE1, b"\x23"),
        (0xE9, b"\x41"),
    ]
    send.reset_mock()
    send_prop = AsyncMock()
    monkeypatch.setattr(cover, "_send_prop", send_prop)
    await cover.async_set_cover_position(**{CoverServiceArgument.POSITION: 0})
    send.assert_not_awaited()
    send_prop.assert_awaited_once_with(
        cover.entity_description.open_close_prop, "close"
    )


@pytest.mark.parametrize("rejected_epc", [0xE1, 0xE9])
async def test_position_reports_partial_rejection(rejected_epc: int) -> None:
    """Report a rejection of either property in the combined request."""
    cover = make_cover(
        DeviceClass.ELECTRIC_GATE, set_epcs=frozenset({0xE0, 0xE1, 0xE9})
    )
    send = cover.coordinator.device_manager.set_properties = AsyncMock(
        return_value=SetRequestResult(
            sent=True,
            response_esv=ESV.SETC_SNA,
            accepted_epcs=frozenset({0xE1, 0xE9} - {rejected_epc}),
            rejected_epcs=frozenset({rejected_epc}),
            unanswered_epcs=frozenset(),
        )
    )
    with pytest.raises(HomeAssistantError):
        await cover.async_set_cover_position(**{CoverServiceArgument.POSITION: 35})
    send.assert_awaited_once()


@pytest.mark.parametrize(("angle", "target"), [(0, 90.0), (90, 0.0), (180, 90.0)])
async def test_toggle_tilt(
    monkeypatch: pytest.MonkeyPatch, angle: int, target: float
) -> None:
    """HA's tilt toggle opens both endpoints and closes intermediate positions."""
    cover = make_cover(
        DeviceClass.ELECTRIC_BLIND_SHADE, properties={0xE2: bytes([angle])}
    )
    send = AsyncMock()
    monkeypatch.setattr(cover, "_send_prop", send)
    await cover.async_toggle_tilt()
    send.assert_awaited_once_with(cover.entity_description.angle_prop, target)
