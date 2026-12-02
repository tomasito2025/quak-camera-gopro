"""aiohttp HTTP server — simulates the GoPro Wi-Fi AP HTTP layer.

Binds to 0.0.0.0:8080 so that any device on the same LAN (or the simulator
itself) can reach it at http://<host-ip>:8080  or  http://10.5.5.9:8080
(the canonical GoPro gateway IP).

In --sim mode the server just runs on localhost; real mode would require
configuring the host adapter as a Wi-Fi AP (platform-specific, out of scope
for this package — documented in README).
"""
from __future__ import annotations

import asyncio
import logging
import socket
from typing import TYPE_CHECKING, Callable

from aiohttp import web

from .routes import routes

if TYPE_CHECKING:
    from ..camera.state import CameraState

log = logging.getLogger(__name__)


class HTTPServer:
    """Wraps an aiohttp.web.Application for the GoPro HTTP API."""

    def __init__(self, cam: "CameraState", host: str = "0.0.0.0", port: int = 8080) -> None:
        self._cam = cam
        self._host = host
        self._port = port
        self._runner: web.AppRunner | None = None

    # ------------------------------------------------------------------
    # Middleware: CORS + logging
    # ------------------------------------------------------------------

    @web.middleware
    async def _log_middleware(self, request: web.Request, handler) -> web.Response:
        log.info("[HTTP] %s %s", request.method, request.path)
        try:
            response = await handler(request)
        except web.HTTPException as exc:
            log.warning("[HTTP] %s %s → %s", request.method, request.path, exc.status)
            raise
        except Exception as exc:
            log.error("[HTTP] Internal error on %s: %s", request.path, exc)
            response = web.Response(status=500, text='{"error":1}')
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "GET,POST,PUT,DELETE,OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        response.headers["X-Quak-Camera"] = "1"
        return response

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def start(self) -> None:
        app = web.Application(middlewares=[self._log_middleware])
        app["cam"] = self._cam
        app.add_routes(routes)

        # OPTIONS pre-flight (CORS)
        async def options_handler(request: web.Request) -> web.Response:
            return web.Response(headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type",
            })
        app.router.add_route("OPTIONS", "/{path_info:.*}", options_handler)

        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, self._host, self._port)
        await site.start()
        self._runner = runner

        local_ip = self._get_local_ip()
        log.info("[HTTP] GoPro API listening on http://%s:%d", local_ip, self._port)
        log.info("[HTTP] Also available at http://0.0.0.0:%d", self._port)

        await self._cam.set_wifi_enabled(local_ip)

    async def stop(self) -> None:
        if self._runner:
            await self._runner.cleanup()

    @staticmethod
    def _get_local_ip() -> str:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return "127.0.0.1"
