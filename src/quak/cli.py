"""CLI entry points for quak-camera.

  quak-gui          — launch the GUI (real hardware if available)
  quak-gui --sim    — launch the GUI in full software simulation
  quak-sim          — headless simulation (no GUI, logs to stdout)
"""
from __future__ import annotations

import asyncio
import logging
import sys
import threading

import click

from .camera.state import CameraState
from .ble.server import create_ble_server
from .wifi.server import HTTPServer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("quak")


# ---------------------------------------------------------------------------
# Shared async core (GUI or headless)
# ---------------------------------------------------------------------------

async def _run_core(cam: CameraState, force_sim: bool) -> None:
    """Start BLE peripheral + HTTP server concurrently."""
    ble = create_ble_server(cam, force_sim=force_sim)
    http = HTTPServer(cam, host="0.0.0.0", port=8080)

    log.info("Starting BLE peripheral …")
    await ble.start()

    log.info("Starting HTTP server on :8080 …")
    await http.start()

    log.info("=" * 56)
    log.info("  Open GoPro simulator running")
    log.info("  BLE name : %s", cam.camera_name)
    log.info("  SSID     : %s", cam.wifi_ssid)
    log.info("  Password : %s", cam.wifi_password)
    log.info("  HTTP API : http://0.0.0.0:8080")
    log.info("  Press Ctrl-C to quit")
    log.info("=" * 56)

    try:
        while True:
            await asyncio.sleep(3600)
    except (asyncio.CancelledError, KeyboardInterrupt):
        pass
    finally:
        await ble.stop()
        await http.stop()


# ---------------------------------------------------------------------------
# GUI entry point
# ---------------------------------------------------------------------------

@click.command(name="quak-gui")
@click.option("--sim", is_flag=True, default=False,
              help="Force software simulation (no real BT/Wi-Fi hardware).")
@click.option("--name", default="Quak C3501", show_default=True,
              help="Camera name broadcast over BLE.")
@click.option("--ssid", default="GP24500123", show_default=True,
              help="Wi-Fi SSID the camera advertises.")
@click.option("--password", default="password1", show_default=True,
              help="Wi-Fi password (must be ≥8 chars).")
@click.option("--port", default=8080, show_default=True,
              help="HTTP server port.")
def gui_main(sim: bool, name: str, ssid: str, password: str, port: int):
    """Launch the Quak GoPro simulator with GUI."""
    try:
        from .gui.app import QuakApp
    except ImportError as exc:
        click.echo(
            f"GUI deps not installed: {exc}\n"
            "Install them with:  pip install 'quak-camera[gui]'",
            err=True,
        )
        sys.exit(1)

    cam = CameraState(
        camera_name=name,
        wifi_ssid=ssid,
        wifi_password=password,
        http_port=port,
    )

    # asyncio event loop runs in a background thread so tkinter owns the main thread
    loop = asyncio.new_event_loop()

    def _bg():
        asyncio.set_event_loop(loop)
        loop.run_until_complete(_run_core(cam, force_sim=sim))

    t = threading.Thread(target=_bg, daemon=True)
    t.start()

    app = QuakApp(cam, loop)
    app.run()

    # Shutdown
    loop.call_soon_threadsafe(loop.stop)
    t.join(timeout=5)


# ---------------------------------------------------------------------------
# Headless entry point
# ---------------------------------------------------------------------------

@click.command(name="quak-sim")
@click.option("--sim", is_flag=True, default=False,
              help="Force software simulation.")
@click.option("--name", default="Quak C3501", show_default=True)
@click.option("--ssid", default="GP24500123", show_default=True)
@click.option("--password", default="password1", show_default=True)
@click.option("--port", default=8080, show_default=True)
def sim_main(sim: bool, name: str, ssid: str, password: str, port: int):
    """Run quak-camera headless (no GUI) — logs to stdout."""
    cam = CameraState(
        camera_name=name,
        wifi_ssid=ssid,
        wifi_password=password,
        http_port=port,
    )
    try:
        asyncio.run(_run_core(cam, force_sim=sim))
    except KeyboardInterrupt:
        log.info("Shutting down.")
