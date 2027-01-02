from __future__ import annotations

import asyncio
from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from pyueboom import UEBoomConnectionError
from pyueboom.att import (
    AttClient,
    parse_characteristic_declarations,
    parse_error_response,
    uuid_from_le_bytes,
)
from pyueboom.const import BATTERY_CHAR_UUID, POWER_CHAR_UUID


def test_uuid16() -> None:
    assert uuid_from_le_bytes(bytes.fromhex("192a")) == BATTERY_CHAR_UUID


def test_uuid128() -> None:
    raw = bytes.fromhex("c6d6dc0d07f547ef9b59630622b01fd3")[::-1]
    assert uuid_from_le_bytes(raw) == POWER_CHAR_UUID


def test_read_by_type_128() -> None:
    entry = bytes.fromhex("0200080300") + bytes.fromhex("c6d6dc0d07f547ef9b59630622b01fd3")[::-1]
    (char,) = parse_characteristic_declarations(bytes([0x09, len(entry)]) + entry)
    assert char.handle == 2
    assert char.value_handle == 3
    assert char.properties == 0x08
    assert char.uuid == POWER_CHAR_UUID


def test_read_by_type_16_multiple() -> None:
    entries = bytes.fromhex("1300021400192a") + bytes.fromhex("1500021600282a")
    chars = list(parse_characteristic_declarations(bytes([0x09, 7]) + entries))
    assert [c.value_handle for c in chars] == [0x14, 0x16]


def test_error_response() -> None:
    err = parse_error_response(bytes.fromhex("010801000a"))
    assert err.request_opcode == 0x08
    assert err.handle == 0x0001
    assert err.error_code == 0x0A


ADDR = "C0:28:8D:00:11:22"
ADAPTER = "00:1A:7D:00:33:44"


@pytest.fixture
def fake_socket() -> Iterator[MagicMock]:
    """Stand in for the Bluetooth socket, which not every Python build has."""
    sock = MagicMock()
    with (
        patch("pyueboom.att.is_supported", return_value=True),
        patch("pyueboom.att.socket") as module,
    ):
        module.socket.return_value = sock
        yield sock


async def test_connect_uses_le_att_channel(fake_socket: MagicMock) -> None:
    loop = asyncio.get_running_loop()
    with patch.object(loop, "sock_connect", AsyncMock()) as connect:
        client = AttClient(ADDR, adapter_address=ADAPTER)
        await client.connect()
    fake_socket.setblocking.assert_called_once_with(False)
    fake_socket.bind.assert_called_once_with((ADAPTER, 0, 4, 1))
    connect.assert_awaited_once_with(fake_socket, (ADDR, 0, 4, 1))
    fake_socket.close.assert_not_called()


async def test_connect_any_adapter_random_address(fake_socket: MagicMock) -> None:
    loop = asyncio.get_running_loop()
    with patch.object(loop, "sock_connect", AsyncMock()) as connect:
        await AttClient(ADDR, random_address=True).connect()
    fake_socket.bind.assert_called_once_with(("00:00:00:00:00:00", 0, 4, 1))
    connect.assert_awaited_once_with(fake_socket, (ADDR, 0, 4, 2))


async def _hang(*args: object) -> None:
    await asyncio.Event().wait()


async def test_connect_timeout(fake_socket: MagicMock) -> None:
    loop = asyncio.get_running_loop()
    with (
        patch.object(loop, "sock_connect", _hang),
        pytest.raises(UEBoomConnectionError, match="timed out"),
    ):
        await AttClient(ADDR, timeout=0.01).connect()
    fake_socket.close.assert_called_once()


async def test_connect_os_error(fake_socket: MagicMock) -> None:
    fake_socket.bind.side_effect = OSError(16, "busy")
    with pytest.raises(UEBoomConnectionError, match="busy"):
        await AttClient(ADDR).connect()
    fake_socket.close.assert_called_once()


async def test_connect_cancelled_closes_socket(fake_socket: MagicMock) -> None:
    loop = asyncio.get_running_loop()
    with patch.object(loop, "sock_connect", _hang):
        task = asyncio.create_task(AttClient(ADDR).connect())
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    fake_socket.close.assert_called_once()


async def test_request_timeout_closes_socket(fake_socket: MagicMock) -> None:
    loop = asyncio.get_running_loop()
    client = AttClient(ADDR, timeout=0.01)
    with (
        patch.object(loop, "sock_connect", AsyncMock()),
        patch.object(loop, "sock_sendall", AsyncMock()),
        patch.object(loop, "sock_recv", _hang),
    ):
        await client.connect()
        with pytest.raises(UEBoomConnectionError, match="timed out"):
            await client.request(b"\x0a\x03\x00")
    fake_socket.close.assert_called_once()
