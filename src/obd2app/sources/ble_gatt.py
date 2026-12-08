"""Pick an ELM327-shaped BLE channel without assuming a vendor UUID."""

from __future__ import annotations

from dataclasses import dataclass

# Assigned Bluetooth SIG services. These are not a guess at the Vgate layout.
# 0x1800 GAP, 0x1801 GATT, 0x180A Device Information, 0x180F Battery.
_SIG_SERVICES = {0x1800, 0x1801, 0x180A, 0x180F}
_WRITE = {"write", "write-without-response"}
_NOTIFY = {"notify", "indicate"}


@dataclass(frozen=True)
class GattChar:
    service_uuid: str
    uuid: str
    properties: frozenset[str]


@dataclass(frozen=True)
class ElmChannel:
    service_uuid: str
    write_uuid: str
    notify_uuid: str


def select_elm_channel(
    chars: list[GattChar],
    *,
    service_uuid: str | None = None,
    write_uuid: str | None = None,
    notify_uuid: str | None = None,
) -> ElmChannel:
    """Use explicit UUIDs when the operator set them, otherwise the first data pair.

    Discovery order is the adapter's order. A characteristic that can both
    write and notify is a valid pair with itself. Standard SIG services are
    skipped because they are not the ELM byte pipe.
    """
    if write_uuid or notify_uuid:
        if not write_uuid or not notify_uuid:
            raise LookupError(
                "Set both bluetooth.write_uuid and bluetooth.notify_uuid, or leave both empty."
            )
        return ElmChannel(service_uuid or "", write_uuid, notify_uuid)

    # Confirmed on a Vgate iCar Pro 2S (IOS-Vlink): service 0x18F0,
    # notify 0x2AF0, write 0x2AF1. Prefer that pair when the device offers it.
    preferred = _preferred_vgate(chars)
    if preferred is not None:
        return preferred

    grouped: dict[str, list[GattChar]] = {}
    for char in chars:
        if _sig_service(char.service_uuid):
            continue
        grouped.setdefault(char.service_uuid, []).append(char)
    for service, group in grouped.items():
        write = next((item for item in group if item.properties & _WRITE), None)
        notify = next((item for item in group if item.properties & _NOTIFY), None)
        if write is not None and notify is not None:
            return ElmChannel(service, write.uuid, notify.uuid)
    raise LookupError(
        "No BLE service offered both a write and a notify characteristic. "
        "Run `python -m obd2app.ble_dump` and set bluetooth.write_uuid and bluetooth.notify_uuid "
        "from that listing."
    )


def _preferred_vgate(chars: list[GattChar]) -> ElmChannel | None:
    notify = next((item for item in chars if _uuid16(item.uuid) == 0x2AF0), None)
    write = next((item for item in chars if _uuid16(item.uuid) == 0x2AF1), None)
    if notify is None or write is None:
        return None
    if _uuid16(notify.service_uuid) not in {None, 0x18F0}:
        return None
    if "notify" not in notify.properties and "indicate" not in notify.properties:
        return None
    if not (write.properties & _WRITE):
        return None
    return ElmChannel(notify.service_uuid or write.service_uuid, write.uuid, notify.uuid)


def _sig_service(uuid: str) -> bool:
    short = _uuid16(uuid)
    return short in _SIG_SERVICES


def _uuid16(uuid: str) -> int | None:
    text = uuid.strip().lower()
    if len(text) == 4:
        try:
            return int(text, 16)
        except ValueError:
            return None
    marker = "-0000-1000-8000-00805f9b34fb"
    if text.endswith(marker) and text.startswith("0000") and len(text) >= 8:
        try:
            return int(text[4:8], 16)
        except ValueError:
            return None
    return None
