"""tkinter GUI for the quak-camera simulator.

Layout
------
┌─────────────────────────────────────────────────────────────────────┐
│  🎥  Quak C3501  ·  HERO13 Black  ·  firmware H23.01.02.00         │  ← header
├──────────────────┬──────────────────────┬───────────────────────────┤
│   BLE STATUS     │   VIEWFINDER         │   Wi-Fi / HTTP LOG        │
│                  │  (animated canvas)   │                           │
│   Phase badge    │                      │   Scrolling log           │
│   Client info    │   REC badge          │   IP / SSID / password    │
│   SSID / PW      │   Timer              │                           │
├──────────────────┴──────────────────────┴───────────────────────────┤
│  [◉ SHUTTER]  [⚙ Settings ▾]  [📶 WiFi ON/OFF]  [💤 Sleep]       │  ← controls
└─────────────────────────────────────────────────────────────────────┘

If customtkinter is installed it is used for theming; otherwise falls
back to plain tkinter/ttk.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
import tkinter as tk
from tkinter import ttk, font
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..camera.state import CameraState

log = logging.getLogger(__name__)

# Try to import customtkinter for a nicer theme
try:
    import customtkinter as ctk
    _CTK = True
except ImportError:
    _CTK = False

# ---------------------------------------------------------------------------
# Colour palette (dark GoPro-ish theme)
# ---------------------------------------------------------------------------

BG        = "#1a1a2e"
BG2       = "#16213e"
BG3       = "#0f3460"
ACCENT    = "#e94560"
GREEN     = "#00d4aa"
YELLOW    = "#f5a623"
WHITE     = "#f0f0f0"
GREY      = "#888899"
FONT_MONO = ("Consolas", 10)
FONT_UI   = ("Segoe UI", 10)
FONT_BIG  = ("Segoe UI", 14, "bold")
FONT_TINY = ("Segoe UI", 8)


# ---------------------------------------------------------------------------
# Animated viewfinder canvas
# ---------------------------------------------------------------------------

class ViewfinderCanvas(tk.Canvas):
    """Fake camera viewfinder with scan-lines, REC badge and timer."""

    def __init__(self, parent, cam: "CameraState", **kw):
        super().__init__(parent, bg="#000000", highlightthickness=0, **kw)
        self._cam = cam
        self._frame = 0
        self._after_id = None
        self._animate()

    def _animate(self):
        self._frame += 1
        self._draw()
        self._after_id = self.after(66, self._animate)   # ~15 fps

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 2 or h < 2:
            return
        cam = self._cam
        f = self._frame

        # Background gradient (simulated with rectangles)
        for i in range(0, h, 4):
            shade = int(10 + 15 * abs((i / h) - 0.5))
            col = f"#{shade:02x}{shade+5:02x}{shade+10:02x}"
            self.create_rectangle(0, i, w, i + 4, fill=col, outline="")

        # Fake horizon line
        hor = int(h * 0.52 + 8 * (0.5 - ((f % 60) / 60.0)))
        self.create_line(0, hor, w, hor, fill="#ffffff22", width=1)

        # Scan-line overlay
        for y in range(0, h, 2):
            self.create_line(0, y, w, y, fill="#00000030", width=1)

        # Corner brackets (viewfinder marks)
        m, l = 12, 18
        for cx, cy in [(m, m), (w - m, m), (m, h - m), (w - m, h - m)]:
            dx = -1 if cx > w / 2 else 1
            dy = -1 if cy > h / 2 else 1
            self.create_line(cx, cy, cx + dx * l, cy, fill=GREEN, width=2)
            self.create_line(cx, cy, cx, cy + dy * l, fill=GREEN, width=2)

        # Centre crosshair
        cx2, cy2 = w // 2, h // 2
        self.create_line(cx2 - 8, cy2, cx2 + 8, cy2, fill="#ffffff88", width=1)
        self.create_line(cx2, cy2 - 8, cx2, cy2 + 8, fill="#ffffff88", width=1)
        self.create_oval(cx2 - 20, cy2 - 20, cx2 + 20, cy2 + 20,
                         outline="#ffffff44", width=1)

        # Settings overlay (bottom-left)
        self.create_text(6, h - 6, anchor="sw",
                         text=f"{cam.resolution.name}  {cam.frame_rate.name}fps  {cam.digital_lens.name}",
                         fill="#ffffffaa", font=FONT_TINY)

        # Battery (top-right)
        bx, by = w - 6, 6
        self.create_text(bx, by, anchor="ne",
                         text=f"🔋 {cam.battery_level}%",
                         fill=GREEN if cam.battery_level > 20 else ACCENT,
                         font=FONT_TINY)

        # SD card (top-right below battery)
        self.create_text(bx, by + 14, anchor="ne",
                         text=f"💾 {cam.sd_remaining_mb // 1024} GB",
                         fill=WHITE, font=FONT_TINY)

        # REC badge
        if cam.is_recording:
            blink = (f // 8) % 2 == 0
            if blink:
                self.create_oval(8, 8, 20, 20, fill=ACCENT, outline="")
                self.create_text(26, 14, anchor="w", text="REC",
                                 fill=ACCENT, font=("Segoe UI", 9, "bold"))
            # Recording timer
            secs = int(cam.recording_seconds())
            mm, ss = divmod(secs, 60)
            hh, mm = divmod(mm, 60)
            timer = f"{hh:02d}:{mm:02d}:{ss:02d}" if hh else f"{mm:02d}:{ss:02d}"
            self.create_text(cx2, 14, anchor="n",
                             text=timer, fill=WHITE,
                             font=("Consolas", 11, "bold"))
        else:
            # Standby
            self.create_text(26, 14, anchor="w", text="STBY",
                             fill=GREY, font=("Segoe UI", 9))

    def destroy(self):
        if self._after_id:
            self.after_cancel(self._after_id)
        super().destroy()


# ---------------------------------------------------------------------------
# BLE status panel
# ---------------------------------------------------------------------------

class BLEPanel(ttk.Frame):
    def __init__(self, parent, cam: "CameraState", **kw):
        super().__init__(parent, **kw)
        self._cam = cam
        self.configure(style="Dark.TFrame")
        self._build()
        cam.add_listener(self._on_state)

    def _build(self):
        tk.Label(self, text="BLUETOOTH", bg=BG2, fg=GREY, font=FONT_TINY).pack(anchor="w", padx=8, pady=(8, 2))

        self._phase_var = tk.StringVar(value="IDLE")
        self._phase_lbl = tk.Label(self, textvariable=self._phase_var,
                                   bg=BG2, fg=GREY, font=FONT_BIG)
        self._phase_lbl.pack(anchor="w", padx=8)

        sep = ttk.Separator(self, orient="horizontal")
        sep.pack(fill="x", padx=8, pady=4)

        for label, attr in [
            ("Name", "camera_name"),
            ("Service", "0xFEA6"),
            ("SSID", "wifi_ssid"),
            ("Password", "wifi_password"),
            ("Client", "ble_client_name"),
        ]:
            row = tk.Frame(self, bg=BG2)
            row.pack(fill="x", padx=8, pady=1)
            tk.Label(row, text=label + ":", bg=BG2, fg=GREY, font=FONT_TINY,
                     width=9, anchor="w").pack(side="left")
            if attr.startswith("0x"):
                val = attr
                tk.Label(row, text=val, bg=BG2, fg=GREEN,
                         font=FONT_MONO).pack(side="left")
            else:
                v = tk.StringVar(value=getattr(self._cam, attr, ""))
                setattr(self, f"_var_{attr}", v)
                tk.Label(row, textvariable=v, bg=BG2, fg=WHITE,
                         font=FONT_MONO).pack(side="left")

        sep2 = ttk.Separator(self, orient="horizontal")
        sep2.pack(fill="x", padx=8, pady=4)

        tk.Label(self, text="GATT CHARACTERISTICS", bg=BG2, fg=GREY, font=FONT_TINY).pack(anchor="w", padx=8)
        chars = [
            ("CMD_REQ",  "b5f90072"),
            ("CMD_RSP",  "b5f90073"),
            ("SET_REQ",  "b5f90074"),
            ("SET_RSP",  "b5f90075"),
            ("QRY_REQ",  "b5f90076"),
            ("QRY_RSP",  "b5f90077"),
            ("SSID",     "b5f90002"),
            ("PASSWORD", "b5f90003"),
        ]
        for name, uuid in chars:
            row = tk.Frame(self, bg=BG2)
            row.pack(fill="x", padx=8, pady=0)
            tk.Label(row, text=name, bg=BG2, fg=GREY, font=FONT_TINY,
                     width=9, anchor="w").pack(side="left")
            tk.Label(row, text=uuid + "…", bg=BG2, fg=BG3,
                     font=FONT_TINY).pack(side="left")

    async def _on_state(self, cam, event: str):
        self._refresh(cam)

    def _refresh(self, cam=None):
        if cam is None:
            cam = self._cam
        phase_colors = {
            "idle": GREY,
            "ble_advertising": YELLOW,
            "ble_paired": GREEN,
            "wifi_creds_sent": GREEN,
            "wifi_connected": ACCENT,
        }
        phase = cam.ble_phase.value
        col = phase_colors.get(phase, GREY)
        self._phase_var.set(phase.upper().replace("_", " "))
        self._phase_lbl.config(fg=col)
        for attr in ["camera_name", "wifi_ssid", "wifi_password", "ble_client_name"]:
            var = getattr(self, f"_var_{attr}", None)
            if var:
                var.set(getattr(cam, attr, ""))


# ---------------------------------------------------------------------------
# Wi-Fi / HTTP log panel
# ---------------------------------------------------------------------------

class WiFiPanel(tk.Frame):
    MAX_LINES = 200

    def __init__(self, parent, cam: "CameraState", **kw):
        super().__init__(parent, **kw)
        self._cam = cam
        self._build()
        cam.add_listener(self._on_state)
        self._setup_log_handler()

    def _build(self):
        tk.Label(self, text="Wi-Fi / HTTP", bg=BG2, fg=GREY, font=FONT_TINY).pack(anchor="w", padx=8, pady=(8, 2))

        # Status row
        row = tk.Frame(self, bg=BG2)
        row.pack(fill="x", padx=8, pady=2)
        tk.Label(row, text="IP:", bg=BG2, fg=GREY, font=FONT_TINY, width=4, anchor="w").pack(side="left")
        self._ip_var = tk.StringVar(value="—")
        tk.Label(row, textvariable=self._ip_var, bg=BG2, fg=GREEN, font=FONT_MONO).pack(side="left")

        row2 = tk.Frame(self, bg=BG2)
        row2.pack(fill="x", padx=8, pady=0)
        tk.Label(row2, text="Port:", bg=BG2, fg=GREY, font=FONT_TINY, width=4, anchor="w").pack(side="left")
        tk.Label(row2, text="8080", bg=BG2, fg=GREEN, font=FONT_MONO).pack(side="left")

        sep = ttk.Separator(self, orient="horizontal")
        sep.pack(fill="x", padx=8, pady=4)

        tk.Label(self, text="REQUEST LOG", bg=BG2, fg=GREY, font=FONT_TINY).pack(anchor="w", padx=8)

        # Log text widget
        self._log = tk.Text(self, bg="#0a0a1a", fg=GREEN, font=FONT_MONO,
                            wrap="word", state="disabled", height=20,
                            relief="flat", highlightthickness=0)
        self._log.pack(fill="both", expand=True, padx=4, pady=4)
        sb = ttk.Scrollbar(self, command=self._log.yview)
        self._log["yscrollcommand"] = sb.set
        # (scrollbar is embedded inside Text widget area for clean look)

    def _setup_log_handler(self):
        """Redirect Python logging to the log widget."""
        handler = _WidgetLogHandler(self._append_log)
        handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
        logging.getLogger("quak").addHandler(handler)

    def _append_log(self, text: str):
        self._log.configure(state="normal")
        self._log.insert("end", text + "\n")
        lines = int(self._log.index("end-1c").split(".")[0])
        if lines > self.MAX_LINES:
            self._log.delete("1.0", f"{lines - self.MAX_LINES}.0")
        self._log.see("end")
        self._log.configure(state="disabled")

    async def _on_state(self, cam, event: str):
        self._ip_var.set(cam.wifi_client_ip or "—")


# ---------------------------------------------------------------------------
# Log handler that writes to a tkinter Text widget
# ---------------------------------------------------------------------------

class _WidgetLogHandler(logging.Handler):
    def __init__(self, callback):
        super().__init__()
        self._cb = callback

    def emit(self, record):
        try:
            msg = self.format(record)
            # Must be called from main thread
            import tkinter
            tkinter._default_root and tkinter._default_root.after(0, self._cb, msg)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Controls bar
# ---------------------------------------------------------------------------

class ControlsBar(tk.Frame):
    def __init__(self, parent, cam: "CameraState", loop: asyncio.AbstractEventLoop, **kw):
        super().__init__(parent, bg=BG, **kw)
        self._cam = cam
        self._loop = loop
        self._build()
        cam.add_listener(self._on_state)

    def _btn(self, text, cmd, **kw):
        b = tk.Button(self, text=text, command=cmd,
                      bg=BG3, fg=WHITE, activebackground=ACCENT,
                      activeforeground=WHITE, relief="flat",
                      padx=14, pady=6, font=FONT_UI,
                      cursor="hand2", **kw)
        b.pack(side="left", padx=4, pady=6)
        return b

    def _build(self):
        self._shutter_btn = self._btn("◉  SHUTTER", self._toggle_shutter)
        self._wifi_btn    = self._btn("📶  Wi-Fi ON", self._toggle_wifi)
        self._photo_btn   = self._btn("📷  Photo", self._take_photo)
        self._sleep_btn   = self._btn("💤  Sleep", self._sleep)

        # Recording indicator label
        self._rec_var = tk.StringVar(value="")
        tk.Label(self, textvariable=self._rec_var, bg=BG, fg=ACCENT,
                 font=("Segoe UI", 10, "bold")).pack(side="left", padx=10)

    def _run(self, coro):
        asyncio.run_coroutine_threadsafe(coro, self._loop)

    def _toggle_shutter(self):
        cam = self._cam
        if cam.is_recording:
            self._run(cam.stop_recording())
        else:
            self._run(cam.start_recording())

    def _toggle_wifi(self):
        cam = self._cam
        if cam.wifi_enabled:
            self._run(cam.set_wifi_disabled())
        else:
            self._run(cam.set_wifi_enabled("127.0.0.1"))

    def _take_photo(self):
        self._run(self._cam.take_photo())

    def _sleep(self):
        log.info("[GUI] Sleep command")

    async def _on_state(self, cam, event: str):
        if cam.is_recording:
            self._shutter_btn.config(text="⏹  STOP", bg=ACCENT)
            self._rec_var.set("● REC")
        else:
            self._shutter_btn.config(text="◉  SHUTTER", bg=BG3)
            self._rec_var.set("")

        if cam.wifi_enabled:
            self._wifi_btn.config(text="📶  Wi-Fi OFF", bg=BG3)
        else:
            self._wifi_btn.config(text="📶  Wi-Fi ON", bg=BG3)


# ---------------------------------------------------------------------------
# Main application window
# ---------------------------------------------------------------------------

class QuakApp:
    def __init__(self, cam: "CameraState", loop: asyncio.AbstractEventLoop):
        self._cam = cam
        self._loop = loop

        self._root = tk.Tk()
        self._root.title(f"Quak Camera Sim — {cam.camera_name}")
        self._root.configure(bg=BG)
        self._root.geometry("1000x620")
        self._root.minsize(800, 500)

        self._build_ui()
        cam.add_listener(self._on_state)

    def _build_ui(self):
        cam = self._cam

        # ── Header ────────────────────────────────────────────────────
        hdr = tk.Frame(self._root, bg=BG3, height=36)
        hdr.pack(fill="x")
        tk.Label(hdr, text=f"🎥  {cam.camera_name}   ·   {cam.model_name}   ·   fw {cam.firmware_version}",
                 bg=BG3, fg=WHITE, font=FONT_UI).pack(side="left", padx=12, pady=6)
        self._status_lbl = tk.Label(hdr, text="IDLE", bg=BG3, fg=GREY, font=FONT_UI)
        self._status_lbl.pack(side="right", padx=12)

        # ── Main 3-column layout ──────────────────────────────────────
        main = tk.Frame(self._root, bg=BG)
        main.pack(fill="both", expand=True)

        # Left: BLE panel
        self._ble_panel = BLEPanel(main, cam, style="Dark.TFrame")
        self._ble_panel.pack(side="left", fill="y", padx=0, pady=0, ipadx=0)
        self._ble_panel.configure(width=200)

        # Right: WiFi panel
        self._wifi_panel = WiFiPanel(main, cam)
        self._wifi_panel.pack(side="right", fill="y", padx=0, pady=0, ipadx=0)

        # Centre: Viewfinder
        vf_frame = tk.Frame(main, bg=BG)
        vf_frame.pack(fill="both", expand=True)
        self._vf = ViewfinderCanvas(vf_frame, cam)
        self._vf.pack(fill="both", expand=True, padx=4, pady=4)

        # ── Controls bar ──────────────────────────────────────────────
        self._controls = ControlsBar(self._root, cam, self._loop)
        self._controls.pack(fill="x", side="bottom")

        # Style
        style = ttk.Style()
        style.configure("Dark.TFrame", background=BG2)

    async def _on_state(self, cam, event: str):
        phase_text = {
            "idle": "IDLE",
            "ble_advertising": "📡 ADVERTISING",
            "ble_paired": "🔵 BLE PAIRED",
            "wifi_creds_sent": "🔑 CREDS SENT",
            "wifi_connected": "✅ Wi-Fi CONNECTED",
        }
        self._status_lbl.config(
            text=phase_text.get(cam.ble_phase.value, cam.ble_phase.value),
            fg=GREEN if "connected" in cam.ble_phase.value else YELLOW,
        )

    def run(self):
        self._root.mainloop()

    def destroy(self):
        try:
            self._root.destroy()
        except Exception:
            pass
