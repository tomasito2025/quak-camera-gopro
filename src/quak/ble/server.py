"""BLE GATT peripheral server — makes the PC look like a GoPro camera.

Uses the ``bless`` library which works on Windows (WinRT), macOS (CoreBluetooth)
and Linux (BlueZ/D-Bus).

In ``--sim`` mode (no real BT hardware or hardware unavailable) the class falls
back to a software-only simulation: it emits the same state events but no radio
is used.  The fallback is detected automatically.
"""
from __future__ import annotations

import asyncio
import logging
import struct
from typing import TYPE_CHECKING, Optional

from ..ble.constants import (
    GOPRO_SERVICE_UUID,
    CONTROL_QUERY_SERVICE_UUID,
    CMD_REQ_UUID, CMD_RSP_UUID,
    SET_REQ_UUID, SET_RSP_UUID,
    QRY_REQ_UUID, QRY_RSP_UUID,
    WIFI_AP_SSID_UUID, WIFI_AP_PASSWORD_UUID, WIFI_AP_POWER_UUID,
    Command, ok_response, error_response, StatusCode,
)

if TYPE_CHECKING:
    from ..camera.state import CameraState

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Try to import bless; fall back gracefully
# ---------------------------------------------------------------------------
try:
    from bless import BlessServer, BlessGATTCharacteristic, GATTCharacteristicProperties, GATTAttributePermissions
    # bless 0.2.x on Python 3.13 uses bleak_winrt which no longer exists;
    # test a deeper import to catch that case early.
    from bless.backends.winrt.server import BlessServerWinRT  # noqa: F401
    _BLESS_AVAILABLE = True
except (ImportError, ModuleNotFoundError):
    _BLESS_AVAILABLE = False
    log.warning("bless/WinRT not fully available — running software-sim BLE mode")


# ---------------------------------------------------------------------------
# Command dispatch
# ---------------------------------------------------------------------------

async def _dispatch_command(data: bytes, cam: "CameraState") -> bytes:
    """Interpret a raw BLE command payload and mutate camera state."""
    if len(data) < 2:
        return error_response(0x00, StatusCode.INVALID_PARAMETER)

    cmd_id = data[1]

    # Shutter on/off
    if data == Command.SHUTTER_START or (cmd_id == 0x01 and len(data) >= 4 and data[3] == 0x01):
        await cam.start_recording()
        return ok_response(cmd_id)

    if data == Command.SHUTTER_STOP or (cmd_id == 0x01 and len(data) >= 4 and data[3] == 0x00):
        await cam.stop_recording()
        return ok_response(cmd_id)

    # Wi-Fi AP enable
    if data == Command.WIFI_AP_ON or (cmd_id == 0x17 and len(data) >= 4 and data[3] == 0x01):
        await cam.set_wifi_enabled()
        return ok_response(cmd_id)

    # Wi-Fi AP disable
    if data == Command.WIFI_AP_OFF or (cmd_id == 0x17 and len(data) >= 4 and data[3] == 0x00):
        await cam.set_wifi_disabled()
        return ok_response(cmd_id)

    # Sleep
    if cmd_id == 0x05:
        log.info("[BLE] Sleep command received")
        return ok_response(cmd_id)

    # HiLight tag
    if cmd_id == 0x18:
        log.info("[BLE] HiLight tag")
        return ok_response(cmd_id)

    # Locate (beep)
    if cmd_id == 0x16:
        log.info("[BLE] Locate %s", "ON" if (len(data) >= 4 and data[3]) else "OFF")
        return ok_response(cmd_id)

    log.warning("[BLE] Unknown command id=0x%02x payload=%s", cmd_id, data.hex())
    return error_response(cmd_id, StatusCode.UNKNOWN_ID)


async def _dispatch_setting(data: bytes, cam: "CameraState") -> bytes:
    """Interpret a settings write payload."""
    if len(data) < 4:
        return error_response(0x00, StatusCode.INVALID_PARAMETER)
    setting_id = data[1]
    value = data[3]
    try:
        changed = await cam.apply_setting(setting_id, value)
        if changed:
            return ok_response(setting_id)
        return error_response(setting_id, StatusCode.UNKNOWN_ID)
    except ValueError:
        return error_response(setting_id, StatusCode.OUT_OF_RANGE)


# ---------------------------------------------------------------------------
# Real BLE server (bless)
# ---------------------------------------------------------------------------

class _RealBLEServer:
    """Wraps a BlessServer to present a GoPro GATT profile."""

    def __init__(self, cam: "CameraState") -> None:
        self._cam = cam
        self._server: Optional["BlessServer"] = None
        self._trigger = asyncio.Event()

    async def start(self) -> None:
        from bless import BlessServer, BlessGATTCharacteristic, GATTCharacteristicProperties, GATTAttributePermissions

        cam = self._cam

        def read_handler(characteristic: BlessGATTCharacteristic, **_) -> bytearray:
            uid = str(characteristic.uuid).lower()
            if uid == WIFI_AP_SSID_UUID.lower():
                return bytearray(cam.wifi_ssid.encode())
            if uid == WIFI_AP_PASSWORD_UUID.lower():
                return bytearray(cam.wifi_password.encode())
            return bytearray()

        def write_handler(characteristic: BlessGATTCharacteristic, value: bytearray, **_):
            uid = str(characteristic.uuid).lower()
            data = bytes(value)
            loop = asyncio.get_event_loop()

            async def handle():
                if uid == CMD_REQ_UUID.lower():
                    rsp = await _dispatch_command(data, cam)
                    rsp_char = server.get_characteristic(CMD_RSP_UUID)
                    if rsp_char:
                        server.update_value(CONTROL_QUERY_SERVICE_UUID, CMD_RSP_UUID)
                elif uid == SET_REQ_UUID.lower():
                    rsp = await _dispatch_setting(data, cam)
                    rsp_char = server.get_characteristic(SET_RSP_UUID)
                    if rsp_char:
                        server.update_value(CONTROL_QUERY_SERVICE_UUID, SET_RSP_UUID)
                elif uid == WIFI_AP_POWER_UUID.lower():
                    if data and data[-1] == 0x01:
                        await cam.set_wifi_enabled()
                    else:
                        await cam.set_wifi_disabled()

            loop.create_task(handle())

        server = BlessServer(name=cam.camera_name, loop=asyncio.get_event_loop())
        server.read_request_func = read_handler
        server.write_request_func = write_handler

        # ── Control & Query service ───────────────────────────────────────
        await server.add_new_service(CONTROL_QUERY_SERVICE_UUID)

        rw = GATTCharacteristicProperties.read | GATTCharacteristicProperties.write_without_response
        notify = GATTCharacteristicProperties.notify
        read = GATTCharacteristicProperties.read
        perm_rw = GATTAttributePermissions.readable | GATTAttributePermissions.writeable
        perm_r = GATTAttributePermissions.readable

        char_map = {
            CMD_REQ_UUID:          (rw,     perm_rw, None),
            CMD_RSP_UUID:          (notify, perm_r,  bytearray([0x00])),
            SET_REQ_UUID:          (rw,     perm_rw, None),
            SET_RSP_UUID:          (notify, perm_r,  bytearray([0x00])),
            QRY_REQ_UUID:          (rw,     perm_rw, None),
            QRY_RSP_UUID:          (notify, perm_r,  bytearray([0x00])),
            WIFI_AP_SSID_UUID:     (read,   perm_r,  bytearray(cam.wifi_ssid.encode())),
            WIFI_AP_PASSWORD_UUID: (read,   perm_r,  bytearray(cam.wifi_password.encode())),
            WIFI_AP_POWER_UUID:    (rw,     perm_rw, None),
        }

        for uuid, (props, perms, initial) in char_map.items():
            await server.add_new_characteristic(
                CONTROL_QUERY_SERVICE_UUID, uuid, props, initial, perms
            )

        self._server = server
        await server.start()
        await cam.set_ble_advertising()
        log.info("[BLE] Advertising as '%s' — waiting for iPhone pairing…", cam.camera_name)

    async def stop(self) -> None:
        if self._server:
            await self._server.stop()


# ---------------------------------------------------------------------------
# Software simulation (no hardware required)
# ---------------------------------------------------------------------------

class _SimBLEServer:
    """Pure-software BLE simulation for --sim mode without BT hardware."""

    def __init__(self, cam: "CameraState") -> None:
        self._cam = cam
        self._running = False

    async def start(self) -> None:
        self._running = True
        cam = self._cam
        await cam.set_ble_advertising()
        log.info("[SIM-BLE] Advertising '%s' (software simulation)", cam.camera_name)
        # Auto-pair after 2 s to demonstrate the flow
        asyncio.get_event_loop().create_task(self._auto_pair())

    async def _auto_pair(self) -> None:
        await asyncio.sleep(2.0)
        cam = self._cam
        await cam.set_ble_paired("AA:BB:CC:DD:EE:FF", "iPhone (simulated)")
        log.info("[SIM-BLE] Paired with simulated iPhone")
        await asyncio.sleep(1.0)
        # Simulate: app reads SSID/password, then sends WIFI_AP_ON
        log.info("[SIM-BLE] App read SSID=%s password=%s", cam.wifi_ssid, cam.wifi_password)
        await asyncio.sleep(0.5)
        await _dispatch_command(Command.WIFI_AP_ON, cam)
        log.info("[SIM-BLE] Wi-Fi AP enabled via BLE command")
        await asyncio.sleep(0.8)
        await cam.set_wifi_enabled("10.5.5.100")
        log.info("[SIM-BLE] iPhone connected to Wi-Fi AP — HTTP layer active")

    async def stop(self) -> None:
        self._running = False


# ---------------------------------------------------------------------------
# Public factory
# ---------------------------------------------------------------------------

def create_ble_server(cam: "CameraState", force_sim: bool = False):
    """Return the best available BLE server for the current platform."""
    if force_sim or not _BLESS_AVAILABLE:
        return _SimBLEServer(cam)
    try:
        return _RealBLEServer(cam)
    except Exception as exc:
        log.warning("[BLE] Could not create real BLE server (%s) — falling back to sim", exc)
        return _SimBLEServer(cam)
