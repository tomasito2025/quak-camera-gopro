"""Shared camera state machine — single source of truth for BLE, HTTP and GUI."""
from __future__ import annotations

import asyncio
import enum
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable


# ---------------------------------------------------------------------------
# Enumerations matching Open GoPro setting IDs
# ---------------------------------------------------------------------------

class RecordingMode(enum.IntEnum):
    VIDEO = 12
    PHOTO = 17
    MULTI_SHOT = 18


class Resolution(enum.IntEnum):
    RES_5_3K = 1
    RES_4K = 4
    RES_2_7K = 6
    RES_1080P = 9
    RES_720P = 12


class FrameRate(enum.IntEnum):
    FPS_240 = 0
    FPS_120 = 1
    FPS_60 = 2
    FPS_30 = 5
    FPS_24 = 6


class DigitalLens(enum.IntEnum):
    WIDE = 0
    NARROW = 2
    SUPERVIEW = 3
    LINEAR = 4
    HYPERVIEW = 7


class ConnectionPhase(enum.Enum):
    """Tracks where we are in the BLE → WiFi handshake."""
    IDLE = "idle"
    BLE_ADVERTISING = "ble_advertising"
    BLE_PAIRED = "ble_paired"
    WIFI_CREDS_SENT = "wifi_creds_sent"
    WIFI_CONNECTED = "wifi_connected"


# ---------------------------------------------------------------------------
# Main state container
# ---------------------------------------------------------------------------

StateListener = Callable[["CameraState", str], Awaitable[None]]


@dataclass
class CameraState:
    # ── Identity ──────────────────────────────────────────────────────────
    camera_name: str = "Quak C3501"
    model_name: str = "HERO13 Black"
    firmware_version: str = "H23.01.02.00"
    serial_number: str = "C3501324500123"
    board_type: str = "0x05"

    # ── BLE ───────────────────────────────────────────────────────────────
    ble_phase: ConnectionPhase = ConnectionPhase.IDLE
    ble_client_address: str = ""
    ble_client_name: str = ""

    # ── Wi-Fi AP ──────────────────────────────────────────────────────────
    wifi_enabled: bool = False
    wifi_ssid: str = "GP24500123"
    wifi_password: str = "password1"          # 8-char GoPro default pattern
    wifi_client_ip: str = ""
    http_port: int = 8080

    # ── Recording ─────────────────────────────────────────────────────────
    is_recording: bool = False
    recording_mode: RecordingMode = RecordingMode.VIDEO
    _record_start: float = field(default=0.0, repr=False)

    # ── Settings ──────────────────────────────────────────────────────────
    resolution: Resolution = Resolution.RES_4K
    frame_rate: FrameRate = FrameRate.FPS_60
    digital_lens: DigitalLens = DigitalLens.WIDE

    # ── Hardware status ───────────────────────────────────────────────────
    battery_level: int = 85
    battery_present: bool = True
    sd_present: bool = True
    sd_capacity_mb: int = 61_440   # 60 GB
    sd_remaining_mb: int = 45_000

    # ── Media counters ────────────────────────────────────────────────────
    num_videos: int = 3
    num_photos: int = 7

    # ── Internal ──────────────────────────────────────────────────────────
    _listeners: list[StateListener] = field(default_factory=list, repr=False)

    # ------------------------------------------------------------------
    # Pub / sub
    # ------------------------------------------------------------------

    def add_listener(self, cb: StateListener) -> None:
        self._listeners.append(cb)

    def remove_listener(self, cb: StateListener) -> None:
        self._listeners.discard(cb)

    async def _emit(self, event: str) -> None:
        for cb in list(self._listeners):
            try:
                await cb(self, event)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # BLE phase helpers
    # ------------------------------------------------------------------

    async def set_ble_advertising(self) -> None:
        self.ble_phase = ConnectionPhase.BLE_ADVERTISING
        await self._emit("ble_advertising")

    async def set_ble_paired(self, address: str, name: str = "") -> None:
        self.ble_phase = ConnectionPhase.BLE_PAIRED
        self.ble_client_address = address
        self.ble_client_name = name or address
        await self._emit("ble_paired")

    async def set_wifi_creds_sent(self) -> None:
        self.ble_phase = ConnectionPhase.WIFI_CREDS_SENT
        await self._emit("wifi_creds_sent")

    async def set_wifi_enabled(self, client_ip: str = "") -> None:
        self.wifi_enabled = True
        self.wifi_client_ip = client_ip
        self.ble_phase = ConnectionPhase.WIFI_CONNECTED
        await self._emit("wifi_connected")

    async def set_wifi_disabled(self) -> None:
        self.wifi_enabled = False
        self.wifi_client_ip = ""
        if self.ble_phase == ConnectionPhase.WIFI_CONNECTED:
            self.ble_phase = ConnectionPhase.BLE_PAIRED
        await self._emit("wifi_disabled")

    async def ble_disconnected(self) -> None:
        self.ble_phase = ConnectionPhase.IDLE
        self.ble_client_address = ""
        self.ble_client_name = ""
        if self.wifi_enabled:
            await self.set_wifi_disabled()
        await self._emit("ble_disconnected")

    # ------------------------------------------------------------------
    # Recording
    # ------------------------------------------------------------------

    async def start_recording(self) -> bool:
        if self.is_recording:
            return False
        self.is_recording = True
        self._record_start = time.monotonic()
        await self._emit("recording_started")
        return True

    async def stop_recording(self) -> bool:
        if not self.is_recording:
            return False
        self.is_recording = False
        if self.recording_mode == RecordingMode.VIDEO:
            self.num_videos += 1
        elif self.recording_mode == RecordingMode.PHOTO:
            self.num_photos += 1
        await self._emit("recording_stopped")
        return True

    async def take_photo(self) -> bool:
        self.num_photos += 1
        await self._emit("photo_taken")
        return True

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    async def apply_setting(self, setting_id: int, value: int) -> bool:
        """Apply a setting by Open GoPro setting ID."""
        changed = True
        if setting_id == 2:
            self.resolution = Resolution(value)
        elif setting_id == 3:
            self.frame_rate = FrameRate(value)
        elif setting_id == 121:
            self.digital_lens = DigitalLens(value)
        elif setting_id == 134:          # recording mode (simplified)
            self.recording_mode = RecordingMode(value)
        else:
            changed = False
        if changed:
            await self._emit("setting_changed")
        return changed

    # ------------------------------------------------------------------
    # Serialisation helpers (Open GoPro JSON shapes)
    # ------------------------------------------------------------------

    def recording_seconds(self) -> float:
        if self.is_recording:
            return time.monotonic() - self._record_start
        return 0.0

    def to_camera_state(self) -> dict:
        """Shape expected by GET /gopro/camera/state."""
        return {
            "status": {
                "1":  int(self.is_recording),
                "2":  self.battery_level,
                "3":  int(self.battery_present),
                "4":  int(self.sd_present),
                "5":  self.sd_remaining_mb,
                "6":  int(self.wifi_enabled),
                "8":  self.num_videos,
                "9":  self.num_photos,
                "13": int(self.ble_phase != ConnectionPhase.IDLE),
                "17": 0,          # live-streaming active
                "19": 0,          # preview streaming active
                "31": 0,          # SD error
                "43": int(self.is_recording),
                "49": self.battery_level,
                "54": self.sd_capacity_mb,
                "55": self.sd_remaining_mb,
                "60": int(self.sd_remaining_mb),
                "70": 0,          # currently ready to record
                "74": int(self.recording_mode),
                "88": int(self.resolution),
                "111": 0,         # timelapse type
            },
            "settings": {
                "2":   int(self.resolution),
                "3":   int(self.frame_rate),
                "121": int(self.digital_lens),
                "134": int(self.recording_mode),
            },
        }

    def to_version_info(self) -> dict:
        """Shape expected by GET /gopro/version."""
        return {
            "info": {
                "model_name": self.model_name,
                "firmware_version": self.firmware_version,
                "serial_number": self.serial_number,
                "board_type": self.board_type,
                "ap_mac": "AA:BB:CC:11:22:33",
                "ap_ssid": self.wifi_ssid,
                "ap_has_changed_ssid": False,
                "git_sha1": "deadbeef",
                "capabilities": [],
            }
        }

    def to_media_list(self) -> dict:
        """Shape expected by GET /gopro/media/list."""
        videos = [
            {
                "n": f"GX01{1000 + i:04d}.MP4",
                "cre": str(int(time.time()) - i * 300),
                "s": str(1_200_000_000 - i * 50_000_000),
                "mod": str(int(time.time()) - i * 300),
                "glrv": "1920x1080",
                "ls": "-1",
                "id": str(i),
            }
            for i in range(self.num_videos)
        ]
        photos = [
            {
                "n": f"GOPR{2000 + i:04d}.JPG",
                "cre": str(int(time.time()) - i * 60),
                "s": "8_500_000",
                "mod": str(int(time.time()) - i * 60),
                "id": str(100 + i),
            }
            for i in range(self.num_photos)
        ]
        return {
            "id": "1234567890",
            "media": [
                {"d": "100GOPRO", "fs": videos + photos}
            ],
        }
