# pyueboom

Async Python library to control **Ultimate Ears BOOM / MEGABOOM** speakers over Bluetooth LE:
power on, power off (standby), power state and battery level, read either by connecting or
passively from advertisements.

It's the protocol library behind the [UE BOOM Home Assistant integration](https://github.com/milliamp/ha-ueboom).

> Not affiliated with Logitech / Ultimate Ears. The protocol was reverse engineered from the
> official app by others (see [Credits](#credits)) and verified on a BOOM 3 (firmware 1.1.0.24).

## Install

Needs Python 3.14 or newer, whose `socket` module can address Bluetooth LE channels.

```bash
pip install https://github.com/milliamp/pyueboom/releases/download/v0.2.0/pyueboom-0.2.0-py3-none-any.whl
```

## Usage

```python
import asyncio
from pyueboom import UEBoom


async def main():
    boom = UEBoom("C0:28:8D:00:11:22", host_mac="00:1A:7D:00:33:44")
    await boom.power_on()  # speaker wakes and connects for audio to host_mac
    state = await boom.update()
    print(state.is_on, state.battery_level, state.name, state.firmware_version)
    await boom.power_off()


asyncio.run(main())
```

CLI:

```bash
python -m pyueboom state C0:28:8D:00:11:22
python -m pyueboom on C0:28:8D:00:11:22 --host-mac 00:1A:7D:00:33:44
python -m pyueboom off C0:28:8D:00:11:22
```

Reconnect the audio from the host it's paired with (BlueZ over D-Bus, Linux), e.g. when the speaker is on but
dropped its A2DP link:

```python
from pyueboom import bluez

if boom.is_on and not boom.audio_connected:
    await bluez.connect_audio(boom.address, adapter="hci0")
```

Passive updates (e.g. from a `BleakScanner` or Home Assistant callback):

```python
boom.set_ble_device_and_advertisement_data(ble_device, advertisement_data)
(
    boom.is_on,
    boom.audio_connected,
    boom.battery_level,
    boom.external_power,
)  # decoded from manufacturer data, no connection needed
```

## Protocol

| What | How |
|---|---|
| Power | **Write Request** (not Write Command) to `c6d6dc0d-07f5-47ef-9b59-630622b01fd3`: 6-byte host MAC + `01` (on) / `02` (off). On power-on the speaker connects A2DP to that host, or to its last host if the MAC is all zeros. |
| State | Read `4356a21c-a599-4b94-a1c8-4b91fca02a9a`: `0x00` standby, any other value on. Bit `0x40` is set while the speaker has an audio (A2DP) connection (`0x20` = on, not connected; `0x40`/`0x60` = connected). |
| Battery | Standard Battery Level `0x2A19`. |
| Advertisement | Manufacturer data, company `0x0003`: byte 2 battery % in bits 0–6 and external power in bit 7 (see below), byte 4 power state, bytes 6–11 last host (standby) or zeros (on), bytes 12–17 speaker address. |

The advertised battery % is coarse (it can still say 100 when `0x2A19` reads 98). Bit 7 of byte 2 is set while
the speaker is on USB power. With a full battery on the charger it clears for about a second every 4–11 s while
the charger tops up, so debounce it before showing it as "plugged in". The standard Battery Power State
characteristic `0x2A1A` reads `01` while the battery is charging and `00` otherwise (on a full battery on the
charger it pulses to `01` for those same seconds).

### Why there is a raw ATT transport

The speakers are dual-mode. You pair them over classic Bluetooth for audio, but they reject
LE bonding. BlueZ then always connects them over the classic bearer, so `bleak` on a local
BlueZ adapter fails with `br-connection-profile-unavailable`. On Linux with a local adapter,
pyueboom therefore opens the LE ATT channel directly with an L2CAP socket, the way `gatttool`
does. Everywhere else, such as ESPHome Bluetooth proxies, it uses `bleak` /
`bleak-retry-connector`. You can force a transport with `transport="raw"` or `transport="bleak"`.

The raw transport needs permission to open Bluetooth sockets. That's the default for root, and
for the Home Assistant container with host networking.

## Credits

- [kancelott/ue-boom-2-bt-le-reverse-engineering](https://github.com/kancelott/ue-boom-2-bt-le-reverse-engineering)
- [Shingyx/BoomSwitch](https://github.com/Shingyx/BoomSwitch) (state characteristic)
- [whayn/ueboom-ctl](https://github.com/whayn/ueboom-ctl), [alessandroaime/homebridge-ueboom](https://github.com/alessandroaime/homebridge-ueboom)

## License

MIT
