"""The bleak transport turns every failure into a library error."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bleak.exc import BleakError

from pyueboom import CharacteristicMissingError, UEBoomConnectionError
from pyueboom.transport import open_connection

ADDR = "C0:28:8D:00:11:22"
DEVICE = SimpleNamespace(address=ADDR, name="My BOOM", details={})


async def _hang(*args: object, **kwargs: object) -> None:
    await asyncio.Event().wait()


@pytest.fixture
def client() -> Iterator[MagicMock]:
    client = MagicMock()
    client.disconnect = AsyncMock()
    client.read_gatt_char = AsyncMock(return_value=bytearray(b"\x40"))
    client.write_gatt_char = AsyncMock()
    with patch("bleak_retry_connector.establish_connection", AsyncMock(return_value=client)):
        yield client


def _open():
    return open_connection(ADDR, DEVICE, mode="bleak", timeout=0.01)


async def test_read_and_write(client: MagicMock) -> None:
    async with _open() as conn:
        assert await conn.read("uuid") == b"\x40"
        await conn.write("uuid", b"\x01")
    client.write_gatt_char.assert_awaited_once()
    client.disconnect.assert_awaited_once()


@pytest.mark.parametrize("failure", [_hang, AsyncMock(side_effect=TimeoutError)])
async def test_timeouts(client: MagicMock, failure: object) -> None:
    """Both our own timeout and one raised inside bleak are converted."""
    client.read_gatt_char = client.write_gatt_char = failure
    async with _open() as conn:
        with pytest.raises(UEBoomConnectionError, match="read timed out"):
            await conn.read("uuid")
        with pytest.raises(UEBoomConnectionError, match="write timed out"):
            await conn.write("uuid", b"\x01")


async def test_bleak_error(client: MagicMock) -> None:
    client.read_gatt_char.side_effect = BleakError("gone")
    async with _open() as conn:
        with pytest.raises(UEBoomConnectionError, match="gone"):
            await conn.read("uuid")


async def test_missing_characteristic(client: MagicMock) -> None:
    client.services.get_characteristic.return_value = None
    async with _open() as conn:
        with pytest.raises(CharacteristicMissingError):
            await conn.read("uuid")


@pytest.mark.parametrize("failure", [_hang, AsyncMock(side_effect=BleakError("gone"))])
async def test_disconnect_failure_keeps_result(client: MagicMock, failure: object) -> None:
    client.disconnect = failure
    async with _open() as conn:
        value = await conn.read("uuid")
    assert value == b"\x40"


@pytest.mark.parametrize("error", [TimeoutError(), BleakError("no slots")])
async def test_connect_failure(error: Exception) -> None:
    with (
        patch("bleak_retry_connector.establish_connection", AsyncMock(side_effect=error)),
        pytest.raises(UEBoomConnectionError, match="BLE connect"),
    ):
        async with _open():
            pass
