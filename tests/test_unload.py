"""Offline tests for integration cleanup."""

from unittest.mock import AsyncMock, MagicMock, Mock

from custom_components.echonet_lite import PLATFORMS, async_unload_entry


async def test_unload_stops_empty_runtime() -> None:
    """A runtime with no devices still needs to be stopped."""
    runtime = MagicMock()
    runtime.__bool__.return_value = False
    runtime.async_stop = AsyncMock()
    entry = Mock(runtime_data=runtime)
    hass = Mock()
    hass.config_entries.async_unload_platforms_or_raise = AsyncMock()

    await async_unload_entry(hass, entry)

    hass.config_entries.async_unload_platforms_or_raise.assert_awaited_once_with(
        entry, PLATFORMS
    )
    runtime.async_stop.assert_awaited_once()
