"""Open GoPro BLE GATT UUID constants and byte-command definitions.

References
----------
https://gopro.github.io/OpenGoPro/ble_2_0
All 128-bit UUIDs follow the GoPro base: b5f9XXXX-aa8d-11e3-9046-0002a5d5c51b
"""

# ---------------------------------------------------------------------------
# Advertising / discovery
# ---------------------------------------------------------------------------

#: Advertised in the GoPro scan response — this is what the app scans for.
GOPRO_SERVICE_UUID = "0000fea6-0000-1000-8000-00805f9b34fb"

# ---------------------------------------------------------------------------
# GoPro 128-bit base UUID helper
# ---------------------------------------------------------------------------

_BASE = "b5f9{xxxx}-aa8d-11e3-9046-0002a5d5c51b"


def gopro_uuid(short: str) -> str:
    """Return full 128-bit UUID from a 4-char GoPro short ID."""
    return _BASE.replace("{xxxx}", short.lower())


# ---------------------------------------------------------------------------
# Control & Query service
# ---------------------------------------------------------------------------

CONTROL_QUERY_SERVICE_UUID = gopro_uuid("0001")

# Characteristics
CMD_REQ_UUID   = gopro_uuid("0072")   # write  — command request
CMD_RSP_UUID   = gopro_uuid("0073")   # notify — command response
SET_REQ_UUID   = gopro_uuid("0074")   # write  — settings request
SET_RSP_UUID   = gopro_uuid("0075")   # notify — settings response
QRY_REQ_UUID   = gopro_uuid("0076")   # write  — query request
QRY_RSP_UUID   = gopro_uuid("0077")   # notify — query response

# ---------------------------------------------------------------------------
# Wi-Fi AP service
# ---------------------------------------------------------------------------

WIFI_AP_SERVICE_UUID = gopro_uuid("0001")  # same service, separate chars

WIFI_AP_SSID_UUID     = gopro_uuid("0002")  # read — camera SSID
WIFI_AP_PASSWORD_UUID = gopro_uuid("0003")  # read — camera password
WIFI_AP_POWER_UUID    = gopro_uuid("0026")  # write — enable/disable WiFi AP

# ---------------------------------------------------------------------------
# Network Management service (HERO11+)
# ---------------------------------------------------------------------------

NETMGMT_SERVICE_UUID = gopro_uuid("0090")
NETMGMT_REQ_UUID     = gopro_uuid("0090")
NETMGMT_RSP_UUID     = gopro_uuid("0091")

# ---------------------------------------------------------------------------
# Command byte sequences (TLV encoding)
# ---------------------------------------------------------------------------

class Command:
    """Raw BLE command byte arrays sent to CMD_REQ_UUID."""

    # Shutter
    SHUTTER_START  = bytes([0x03, 0x01, 0x01, 0x01])  # len=3, id=1, len=1, val=1
    SHUTTER_STOP   = bytes([0x03, 0x01, 0x01, 0x00])  # len=3, id=1, len=1, val=0

    # Sleep
    SLEEP          = bytes([0x01, 0x05])

    # Wi-Fi AP on/off
    WIFI_AP_ON     = bytes([0x03, 0x17, 0x01, 0x01])
    WIFI_AP_OFF    = bytes([0x03, 0x17, 0x01, 0x00])

    # Highlight (HiLight tag)
    HILIGHT        = bytes([0x01, 0x18])

    # Locate (beep)
    LOCATE_ON      = bytes([0x03, 0x16, 0x01, 0x01])
    LOCATE_OFF     = bytes([0x03, 0x16, 0x01, 0x00])

    # Preset loading (simplified)
    LOAD_PRESET    = bytes([0x06, 0x40, 0x04, 0x00, 0x00, 0x00, 0x00])


# ---------------------------------------------------------------------------
# Response status codes
# ---------------------------------------------------------------------------

class StatusCode:
    SUCCESS           = 0x00
    ERROR             = 0x01
    INVALID_PARAMETER = 0x02
    OUT_OF_RANGE      = 0x03
    UNKNOWN_ID        = 0x0D


def ok_response(cmd_id: int) -> bytes:
    """Build a minimal 'success' TLV response for a given command ID."""
    return bytes([0x02, cmd_id, StatusCode.SUCCESS])


def error_response(cmd_id: int, code: int = StatusCode.ERROR) -> bytes:
    return bytes([0x02, cmd_id, code])
