# HEMS Echonet Lite Integration for Home Assistant

[![English](https://img.shields.io/badge/lang-en-blue)](README.md)
[![日本語](https://img.shields.io/badge/lang-ja-lightgrey)](README.ja.md)
[![Validate](https://github.com/sayurin/hems_echonet_lite/actions/workflows/validate.yml/badge.svg)](https://github.com/sayurin/hems_echonet_lite/actions/workflows/validate.yml)
[![License](https://img.shields.io/github/license/sayurin/hems_echonet_lite)](https://github.com/sayurin/hems_echonet_lite/blob/master/LICENSE)
[![Version](https://img.shields.io/github/v/release/sayurin/hems_echonet_lite)](https://github.com/sayurin/hems_echonet_lite/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/sayurin/hems_echonet_lite/latest/total)](https://github.com/sayurin/hems_echonet_lite/releases/latest)
[![Stars](https://img.shields.io/github/stars/sayurin/hems_echonet_lite?style=flat&color=gold)](https://github.com/sayurin/hems_echonet_lite)
[![Sponsor](https://img.shields.io/github/sponsors/sayurin?color=darksalmon)](https://github.com/sponsors/sayurin)

This Home Assistant integration lets you control and monitor ECHONET Lite devices on your home network. It communicates directly with devices over your local network, so no cloud service, account, or API key is required.

## Before Installing

- Requires Home Assistant **2026.12.2 or later**.
- Your device must support ECHONET Lite and be reachable from Home Assistant on your local network.
- IPv4 UDP multicast traffic (`224.0.23.0:3610`) must be allowed on your network. Guest Wi-Fi, VLAN, or router settings that isolate devices may prevent discovery.
- If Home Assistant runs in a container or virtual machine, its network must allow multicast traffic.
- Some devices require ECHONET Lite to be enabled in the manufacturer's settings or app.

## Supported Devices and Features

The integration discovers devices automatically and creates Home Assistant entities for the information and controls each device exposes. Examples include:

- Air conditioner operation, temperature, swing, and fan speed
- Air cleaner operation
- Water heater operation mode, target temperature, and water temperature
- Electric lock state
- Electric shutter and blind control
- Lighting on/off and brightness
- Solar generation, storage battery, and electricity meter data

The following device classes have been tested with real hardware. The table shows their dedicated Home Assistant platforms; a blank entry means there is no dedicated platform for that class.

| Device | Class code | Dedicated platform |
|--------|------------|--------------------|
| Home air conditioner | `0x0130` | `climate` |
| Air cleaner | `0x0135` | `fan` |
| Electrically operated rain door/shutter | `0x0263` | `cover`; `lock` when lock information is available |
| Electric water heater | `0x026B` | `water_heater` |
| Electric lock | `0x026F` | `lock` |
| Instantaneous water heater | `0x0272` | |
| Bathroom heating dryer | `0x0273` | |
| Residential solar power generation | `0x0279` | |
| Floor heater | `0x027B` | |
| Storage battery | `0x027D` | |
| Electric vehicle charger/discharger | `0x027E` | |
| Watt-hour meter | `0x0280` | |
| Water flow meter | `0x0281` | |
| Gas meter | `0x0282` | |
| Power distribution board metering | `0x0287` | |
| General lighting | `0x0290` | `light` |
| Mono-functional lighting | `0x0291` | `light` |
| Lighting system | `0x02A3` | `light` |
| Multiple input PCS | `0x02A5` | |
| Hybrid water heater | `0x02A6` | |
| Refrigerator | `0x03B7` | |
| Oven | `0x03B8` | |
| Rice cooker | `0x03BB` | |
| Switch (JEM-A/HA terminals) | `0x05FD` | |
| Controller | `0x05FF` | |

Properties not handled by a dedicated platform, and properties of devices without one, are mapped to generic platforms according to their values and whether they can be read or written:

| Home Assistant platform | Properties mapped to it |
|-------------------------|-------------------------|
| `sensor` | Read-only numeric values, options, dates, datetimes, and durations |
| `binary_sensor` | Read-only on/off values |
| `switch` | Writable on/off values |
| `select` | Writable properties with multiple options |
| `number` | Writable numeric values and durations |
| `button` | Write-only properties with one available action |
| `date` | Writable calendar dates |
| `datetime` | Writable datetimes |
| `time` | Writable clock times |

Not every entity is created for every device. The available platforms and entities depend on the properties exposed by the device.

**Testing a device class does not guarantee that every manufacturer and model in that class will work.** Supported controls and information vary by model. Other device classes may also be detected and supported, but have not been tested with real hardware.

<!-- ha-marketplace:exclude-start -->
## Installation

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=sayurin&repository=hems_echonet_lite&category=integration)

1. Select the button above, or search for **HEMS Echonet Lite** in **Settings → Marketplace**.
2. Select **Install**, review the displayed version, and confirm.
3. In the setup flow, select the network interface used to communicate with your devices. If Home Assistant asks you to restart, do so before continuing setup.
<!-- ha-marketplace:exclude-end -->

## Configuration

If you closed the setup flow, go to **Settings → Devices & Services → Add Integration** and search for **HEMS Echonet Lite**. **Auto** (listen on all interfaces) is recommended for the network interface. If Home Assistant has multiple network interfaces, select the one that can reach your devices.

Once configured, the integration discovers devices on your network automatically. Only one instance can be configured per Home Assistant installation. You can change the network interface later using **Reconfigure** on the integration.

## Raw property actions

The administrator-only `echonet_lite.get_property` action reads one EPC directly
from a device and returns the raw EDT as a list of byte values in `edt`, for
example `[0, 2, 255]`. Enter the EPC as a number from 128 to 255; for example,
244 is `0xF4`.
The action only reads properties advertised as readable and does not fall back
to cached values.

`echonet_lite.set_property` writes a complete EDT supplied by the user as a list
of 1 to 255 integers, each from 0 to 255. Raw
writes are disabled by default. In the integration's options, explicitly allow
the desired device and EPC pair first. The device must also advertise the EPC as
writable. The integration does not interpret, modify, or merge the bytes. Verify
the value and its effect for your device before using this action.

Reads and writes are separate requests: another controller may change the
property between them. A SET acknowledgment does not guarantee the intended
behavior, and an unanswered SET may still have been applied. Neither action
automatically retries.

For example, read EPC `0xF4` and save the result in an automation or script:

```yaml
- action: echonet_lite.get_property
  data:
    device_id: "<device ID>"
    epc: 244
  response_variable: property
```

The response's `property.edt` can be inspected in later steps. Do not write a
modified value unless you understand the device-specific property format.
To write, supply your verified complete EDT:

```yaml
- action: echonet_lite.set_property
  data:
    device_id: "<device ID>"
    epc: 244
    edt: [0, 2, 255] # Example only; use a verified value for your device.
```

## Limitations

- IPv4 networks only.
- UDP multicast is required for device discovery and communication. The integration cannot work if network equipment or the Home Assistant host blocks multicast.
- Information and controls that a device does not expose or support for reading or writing are unavailable.
- State updates use device notifications and periodic communication. Response times and update intervals vary by device; instant updates are not guaranteed.

## Troubleshooting

### No devices are discovered

1. Check that the device is powered on and connected to the network.
2. Confirm that ECHONET Lite is enabled on the device.
3. Check that Home Assistant and the device can communicate on the same network and that UDP multicast (`224.0.23.0:3610`) is not blocked. If you use guest Wi-Fi or VLANs, check the inter-network communication settings.
4. If Home Assistant has multiple network interfaces, try changing the interface selected for the integration.
5. Check the Home Assistant logs and **Settings → System → Repairs** for issues reported by this integration.

For help with device discovery or compatibility, see [GitHub Issues](https://github.com/sayurin/hems_echonet_lite/issues). When reporting an issue, include the device manufacturer and model, Home Assistant version, network setup, and relevant logs.

## Removing the Integration

In Home Assistant, go to **Settings → Devices & Services**, select **HEMS Echonet Lite**, and delete the integration. If you also want to remove it from HACS, delete the Home Assistant integration first.

<!-- ha-marketplace:exclude-start -->
## Development dependency security

As a temporary workaround for the unpatched `orjson` vulnerabilities, the uv development environment excludes `orjson`. Home Assistant 2026.12.2 supplies the patched `meteorjson` fork and a compatibility shim for `orjson` imports. The excluded package remains a declared dependency of Home Assistant and some of its dependencies.
<!-- ha-marketplace:exclude-end -->

## Related Links

- [ECHONET Consortium](https://echonet.jp/)
- [pyhems — ECHONET Lite protocol library](https://github.com/sayurin/pyhems)
