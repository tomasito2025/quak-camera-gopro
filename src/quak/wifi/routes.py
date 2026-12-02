"""Open GoPro HTTP API routes — aiohttp RouteTableDef.

Implements the subset of the Open GoPro v2.0 HTTP spec that the official
GoPro iOS/Android app uses during a normal session:

  GET  /gopro/version
  GET  /gopro/camera/state
  GET  /gopro/camera/presets/get
  GET  /gopro/media/list
  GET  /gopro/media/info?path=...
  GET  /gopro/camera/stream/start      (preview stream stub)
  GET  /gopro/camera/stream/stop
  GET  /gp/gpControl/status            (legacy endpoint)
  GET  /gp/gpControl/info              (legacy)
  POST /gopro/camera/shutter/start
  POST /gopro/camera/shutter/stop
  POST /gopro/camera/presets/set
  PUT  /gopro/camera/setting           (body: {"setting": id, "option": val})
  DELETE /gopro/media/delete/file?path=...

All responses are JSON with the shape the app expects.
"""
from __future__ import annotations

import json
import logging
import time
from typing import TYPE_CHECKING

from aiohttp import web

if TYPE_CHECKING:
    from ..camera.state import CameraState

log = logging.getLogger(__name__)

routes = web.RouteTableDef()


# ---------------------------------------------------------------------------
# Helper: grab camera state from app
# ---------------------------------------------------------------------------

def _cam(request: web.Request) -> "CameraState":
    return request.app["cam"]


def _ok(**kwargs) -> web.Response:
    return web.Response(
        content_type="application/json",
        text=json.dumps({"error": 0, **kwargs}),
    )


def _json(data: dict) -> web.Response:
    return web.Response(
        content_type="application/json",
        text=json.dumps(data),
    )


# ---------------------------------------------------------------------------
# Version / info
# ---------------------------------------------------------------------------

@routes.get("/gopro/version")
async def get_version(request: web.Request) -> web.Response:
    return _json(_cam(request).to_version_info())


@routes.get("/gp/gpControl/info")
async def get_info_legacy(request: web.Request) -> web.Response:
    return _json(_cam(request).to_version_info())


# ---------------------------------------------------------------------------
# Camera state
# ---------------------------------------------------------------------------

@routes.get("/gopro/camera/state")
async def get_state(request: web.Request) -> web.Response:
    return _json(_cam(request).to_camera_state())


@routes.get("/gp/gpControl/status")
async def get_status_legacy(request: web.Request) -> web.Response:
    state = _cam(request).to_camera_state()
    return _json({"status": state["status"], "settings": state["settings"]})


# ---------------------------------------------------------------------------
# Shutter
# ---------------------------------------------------------------------------

@routes.get("/gopro/camera/shutter/start")
@routes.post("/gopro/camera/shutter/start")
async def shutter_start(request: web.Request) -> web.Response:
    cam = _cam(request)
    ok = await cam.start_recording()
    log.info("[HTTP] Shutter START — was_idle=%s", ok)
    return _ok()


@routes.get("/gopro/camera/shutter/stop")
@routes.post("/gopro/camera/shutter/stop")
async def shutter_stop(request: web.Request) -> web.Response:
    cam = _cam(request)
    ok = await cam.stop_recording()
    log.info("[HTTP] Shutter STOP — was_recording=%s", ok)
    return _ok()


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

@routes.get("/gopro/camera/setting")
@routes.put("/gopro/camera/setting")
async def set_setting(request: web.Request) -> web.Response:
    cam = _cam(request)
    try:
        body = await request.json()
        setting_id = int(body.get("setting", 0))
        value = int(body.get("option", 0))
    except Exception:
        # Also accept query params (legacy)
        setting_id = int(request.rel_url.query.get("setting", 0))
        value = int(request.rel_url.query.get("option", 0))
    changed = await cam.apply_setting(setting_id, value)
    return _ok() if changed else web.Response(status=400, text='{"error":1}')


# Legacy path /gp/gpControl/setting/X/Y
@routes.get(r"/gp/gpControl/setting/{setting_id:\d+}/{value:\d+}")
async def set_setting_legacy(request: web.Request) -> web.Response:
    cam = _cam(request)
    setting_id = int(request.match_info["setting_id"])
    value = int(request.match_info["value"])
    await cam.apply_setting(setting_id, value)
    return _ok()


# ---------------------------------------------------------------------------
# Presets
# ---------------------------------------------------------------------------

@routes.get("/gopro/camera/presets/get")
async def get_presets(request: web.Request) -> web.Response:
    return _json({
        "presetGroupArray": [
            {
                "id": 1000,
                "canAddPreset": False,
                "icon": 1,
                "presetArray": [
                    {"id": 0, "isModified": False, "isFixed": True, "settingArray": [],
                     "titleNumber": 0, "userDefined": False, "icon": 2, "customName": "Standard"},
                    {"id": 1, "isModified": False, "isFixed": True, "settingArray": [],
                     "titleNumber": 1, "userDefined": False, "icon": 3, "customName": "Activity"},
                    {"id": 2, "isModified": False, "isFixed": True, "settingArray": [],
                     "titleNumber": 2, "userDefined": False, "icon": 4, "customName": "Cinematic"},
                ],
            }
        ]
    })


@routes.post("/gopro/camera/presets/set")
async def set_preset(request: web.Request) -> web.Response:
    body = await request.json()
    log.info("[HTTP] Load preset id=%s", body.get("id"))
    return _ok()


# ---------------------------------------------------------------------------
# Media
# ---------------------------------------------------------------------------

@routes.get("/gopro/media/list")
async def media_list(request: web.Request) -> web.Response:
    return _json(_cam(request).to_media_list())


@routes.get("/gp/gpMediaList")
async def media_list_legacy(request: web.Request) -> web.Response:
    return _json(_cam(request).to_media_list())


@routes.get("/gopro/media/info")
async def media_info(request: web.Request) -> web.Response:
    path = request.rel_url.query.get("path", "")
    return _json({
        "cre": str(int(time.time())),
        "s": "1200000000",
        "ls": "-1",
        "path": path,
    })


@routes.delete("/gopro/media/delete/file")
async def delete_file(request: web.Request) -> web.Response:
    path = request.rel_url.query.get("path", "")
    log.info("[HTTP] DELETE media file %s", path)
    return _ok()


# ---------------------------------------------------------------------------
# Preview / streaming (stub)
# ---------------------------------------------------------------------------

@routes.get("/gopro/camera/stream/start")
async def stream_start(request: web.Request) -> web.Response:
    log.info("[HTTP] Preview stream START (stub)")
    return _ok(port=8554, path="live")


@routes.get("/gopro/camera/stream/stop")
async def stream_stop(request: web.Request) -> web.Response:
    log.info("[HTTP] Preview stream STOP")
    return _ok()


# Legacy preview
@routes.get("/gp/gpControl/execute")
async def execute_legacy(request: web.Request) -> web.Response:
    p1 = request.rel_url.query.get("p1", "")
    log.info("[HTTP] Legacy execute p1=%s", p1)
    return _ok()


# ---------------------------------------------------------------------------
# Keep-alive / analytics (the app pings these)
# ---------------------------------------------------------------------------

@routes.get("/gopro/camera/analytics/set_client_info")
async def analytics(request: web.Request) -> web.Response:
    return _ok()


@routes.get("/gopro/camera/keep_alive")
async def keep_alive(request: web.Request) -> web.Response:
    return _ok()
