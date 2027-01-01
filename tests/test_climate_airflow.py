"""Offline tests for independent airflow controls on standard ECHONET Lite."""

from itertools import product
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.components.climate import SWING_HORIZONTAL, ClimateEntityFeature
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pyhems import EOJ, ESV, DeviceClass, NodeState, Property

from custom_components.echonet_lite.climate import (
    _DESCRIPTIONS,
    EchonetLiteClimate,
    _axis_mode,
    _axis_update,
)

AXIS_EPCS = frozenset({0xA1, 0xA3, 0xA4, 0xA5})


def make_climate(
    *,
    get_epcs: frozenset[int] = AXIS_EPCS,
    set_epcs: frozenset[int] = AXIS_EPCS,
    properties: dict[int, bytes] | None = None,
) -> EchonetLiteClimate:
    """Create an offline entity using actual pyhems definitions."""
    class_code = DeviceClass.HOME_AIR_CONDITIONER
    node = NodeState(
        eoj=EOJ((class_code << 8) | 1),
        properties=properties
        if properties is not None
        else {
            0xA1: bytes([0x43]),
            0xA3: bytes([0x42]),
            0xA4: bytes([0x41]),
            0xA5: bytes([0x5F]),
        },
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
    coordinator = Mock()
    coordinator.device_info_cache = {}
    coordinator.device_manager.poll_device = AsyncMock(
        side_effect=lambda *args, **kwargs: Mock(
            esv=ESV.GET_RES,
            properties=tuple(
                Property(epc=epc, edt=edt) for epc, edt in node.properties.items()
            ),
        )
    )
    return EchonetLiteClimate(coordinator, node, _DESCRIPTIONS[class_code])


def mock_send(
    climate: EchonetLiteClimate,
    monkeypatch: pytest.MonkeyPatch,
    *,
    reset_auto: bool = False,
    permanent: bool = False,
) -> AsyncMock:
    def apply(props: list[Property]) -> None:
        climate._node.properties.update({p.epc: p.edt for p in props})
        if permanent or (reset_auto and any(p.epc == 0xA3 for p in props)):
            climate._node.properties[0xA1] = bytes([0x42])

    send = AsyncMock(side_effect=apply)
    monkeypatch.setattr(climate, "_send_properties", send)
    return send


@pytest.mark.parametrize(
    ("auto", "swing", "axis", "mode"),
    list(product(range(4), range(4), (1, 2), ("auto", "swing", "central"))),
)
def test_axis_update_preserves_other_axis(auto, swing, axis, mode):
    """Stop/start automatic movement on a single axis, preserving opposite flags."""
    next_auto, next_swing = _axis_update(auto, swing, axis, mode)
    opposite = 3 ^ axis
    assert auto & opposite == next_auto & opposite
    assert swing & opposite == next_swing & opposite
    assert _axis_mode(next_auto, next_swing, axis, "central") == mode


def test_independent_features_and_readback():
    climate = make_climate()
    assert climate.supported_features & ClimateEntityFeature.SWING_MODE
    assert climate.supported_features & ClimateEntityFeature.SWING_HORIZONTAL_MODE
    assert climate.swing_mode == "auto"
    assert climate.swing_horizontal_mode == "swing"
    assert "uppermost" in climate.swing_modes
    assert climate.swing_horizontal_modes == [
        "auto",
        "l",
        "lc",
        "c",
        "rc",
        "r",
        "l_r",
        "swing",
    ]


@pytest.mark.parametrize("epc", sorted(AXIS_EPCS))
def test_missing_get_or_set_uses_legacy_combined_swing(epc):
    for missing in ("get", "set"):
        kwargs = {f"{missing}_epcs": AXIS_EPCS - {epc}}
        climate = make_climate(**kwargs)
        assert (
            not climate.supported_features & ClimateEntityFeature.SWING_HORIZONTAL_MODE
        )
        assert climate.swing_mode == SWING_HORIZONTAL


async def test_vertical_swing_keeps_horizontal_swing(monkeypatch):
    climate = make_climate()
    send = mock_send(climate, monkeypatch)
    await climate.async_set_swing_mode("swing")
    send.assert_awaited_once()
    assert [(p.epc, p.edt) for p in send.await_args.args[0]] == [
        (0xA1, bytes([0x42])),
        (0xA3, bytes([0x43])),
    ]


async def test_horizontal_position_keeps_vertical_auto(monkeypatch):
    climate = make_climate()
    send = mock_send(climate, monkeypatch)
    await climate.async_set_swing_horizontal_mode("c")
    send.assert_awaited_once()
    props = send.await_args.args[0]
    assert [p.epc for p in props] == [0xA3, 0xA5]
    assert props[0].edt == bytes([0x31])
    assert props[1] == climate._horizontal_position.make_property("c")


async def test_unknown_flags_do_not_write(monkeypatch):
    climate = make_climate(properties={0xA1: bytes([0x43])})
    send = mock_send(climate, monkeypatch)
    with pytest.raises(HomeAssistantError):
        await climate.async_set_swing_mode("swing")
    send.assert_not_awaited()


async def test_invalid_position_does_not_write(monkeypatch):
    climate = make_climate()
    send = mock_send(climate, monkeypatch)
    with pytest.raises(ServiceValidationError):
        await climate.async_set_swing_horizontal_mode("not_a_position")
    send.assert_not_awaited()


async def test_device_side_effect_reconciled_once(monkeypatch):
    climate = make_climate()
    send = mock_send(climate, monkeypatch, reset_auto=True)
    await climate.async_set_swing_horizontal_mode("c")
    assert send.await_count == 2
    assert [(p.epc, p.edt) for p in send.await_args.args[0]] == [(0xA1, bytes([0x43]))]
    assert climate.swing_mode == "auto"
    assert climate.swing_horizontal_mode == "c"


async def test_unretained_settings_fail_without_retry_loop(monkeypatch):
    climate = make_climate()
    send = mock_send(climate, monkeypatch, permanent=True)
    with pytest.raises(HomeAssistantError, match="did not retain"):
        await climate.async_set_swing_horizontal_mode("c")
    assert send.await_count == 2


async def test_noop_does_not_send(monkeypatch):
    climate = make_climate()
    send = mock_send(climate, monkeypatch)
    await climate.async_set_swing_mode("auto")
    send.assert_not_awaited()


def test_active_advanced_position_is_not_hidden():
    climate = make_climate(
        properties={
            0xA1: bytes([0x42]),
            0xA3: bytes([0x31]),
            0xA4: bytes([0x41]),
            0xA5: bytes([0x5F]),
        }
    )
    assert climate.swing_horizontal_mode == "lc_c_rc_r"
    assert climate.swing_horizontal_mode in climate.swing_horizontal_modes
