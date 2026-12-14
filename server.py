"""HTTPS + WebSocket server bridging a phone tilt wheel to Assetto Corsa.

Run with:
    .venv\\Scripts\\python.exe server.py
"""

from __future__ import annotations

import argparse
import asyncio
from contextlib import asynccontextmanager
import io
import json
from pathlib import Path
import time
from typing import Any, Dict, Optional, Set
import webbrowser

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import qrcode
import qrcode.image.svg
import uvicorn

from ffb import ACPhysicsFFBReader
from gamepad import VirtualWheelGamepad
from tls_utils import ensure_tls_cert, get_primary_lan_ip

BASE_DIR = Path(__file__).parent.resolve()
STATIC_DIR = BASE_DIR / "static"
CERT_DIR = BASE_DIR / "certs"

SERVER_PORT = 8443
WATCHDOG_TIMEOUT_SEC = 0.45


class ControllerHub:
    """Tracks the active phone controller, PC monitors, and telemetry metrics."""

    def __init__(self) -> None:
        self.gamepad = VirtualWheelGamepad()
        self.ac_ffb = ACPhysicsFFBReader()
        self.active_phone: Optional[WebSocket] = None
        self.phone_ip: Optional[str] = None
        self.monitors: Set[WebSocket] = set()
        self._packet_times: list[float] = []
        self.packet_hz: float = 0.0
        self.last_broadcast: float = 0.0
        self.lan_ip: str = get_primary_lan_ip()
        self.port: int = SERVER_PORT
        self.open_browser: bool = False
        self.ffb_heavy: float = 0.0
        self.ffb_light: float = 0.0
        self.ffb_intensity: float = 0.0
        self.ffb_source: str = "idle"
        self.test_ffb_until: float = 0.0

    @property
    def phone_url(self) -> str:
        return f"https://{self.lan_ip}:{self.port}"

    @property
    def pc_url(self) -> str:
        return f"https://localhost:{self.port}/pc"

    def make_qr_svg(self) -> str:
        qr = qrcode.QRCode(border=2, box_size=10)
        qr.add_data(self.phone_url)
        qr.make(fit=True)
        img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
        buf = io.BytesIO()
        img.save(buf)
        return buf.getvalue().decode("utf-8")

    def print_startup_banner(self) -> None:
        qr = qrcode.QRCode(border=1)
        qr.add_data(self.phone_url)
        qr.make(fit=True)

        print("\n" + "=" * 62)
        print("  AC_tilt — ASSETTO CORSA MOBILE TILT WHEEL CONTROLLER")
        print("=" * 62)
        print(f"  Phone URL    : {self.phone_url}")
        print(f"  PC Dashboard : {self.pc_url}")
        if self.gamepad.driver_ready:
            print("  Virtual Pad  : READY (Xbox 360 Controller via ViGEmBus)")
        else:
            print("  Virtual Pad  : PREVIEW MODE (ViGEmBus driver not detected)")
            print("                 Run install_driver.bat once to enable Xbox 360 output.")
        print("-" * 62)
        print("  Scan this QR code with your Android phone (same Wi-Fi):")
        print("  Note: Tap 'Advanced' -> 'Proceed' on the self-signed HTTPS warning.\n")
        qr.print_ascii(invert=True)
        print("=" * 62 + "\n", flush=True)

    def record_packet(self) -> None:
        now = time.monotonic()
        self._packet_times.append(now)
        cutoff = now - 1.0
        while self._packet_times and self._packet_times[0] < cutoff:
            self._packet_times.pop(0)
        self.packet_hz = float(len(self._packet_times))

    def snapshot(self) -> Dict[str, Any]:
        return {
            "type": "telemetry",
            "connected": self.active_phone is not None,
            "phone_ip": self.phone_ip,
            "hz": round(self.packet_hz, 1),
            "state": self.gamepad.state.to_dict(),
            "driver": self.gamepad.status_dict(),
            "ffb": {
                "heavy": round(self.ffb_heavy, 3),
                "light": round(self.ffb_light, 3),
                "intensity": round(self.ffb_intensity, 3),
                "source": self.ffb_source,
                "ac_active": self.ac_ffb.ac_active,
            },
        }

    async def broadcast_monitors(self, force: bool = False) -> None:
        if not self.monitors:
            return
        now = time.monotonic()
        if not force and (now - self.last_broadcast) < (1.0 / 30.0):
            return
        self.last_broadcast = now
        payload = json.dumps(self.snapshot())
        dead: list[WebSocket] = []
        for ws in list(self.monitors):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.monitors.discard(ws)


hub = ControllerHub()


async def _watchdog_loop() -> None:
    """Reset gamepad to neutral if phone input stalls (e.g. Wi-Fi drop/sleep)."""
    was_active = False
    while True:
        await asyncio.sleep(0.15)
        now = time.monotonic()
        if hub.active_phone is not None:
            age = now - hub.gamepad.state.updated_at
            if age > WATCHDOG_TIMEOUT_SEC:
                hub.packet_hz = 0.0
                if was_active:
                    hub.gamepad.reset_neutral()
                    was_active = False
                    await hub.broadcast_monitors(force=True)
            else:
                was_active = True
        else:
            if was_active:
                hub.gamepad.reset_neutral()
                was_active = False
                await hub.broadcast_monitors(force=True)


async def _ffb_loop() -> None:
    """Streams dual-source Force Feedback (XInput rumble + AC Shared Memory) to phone."""
    last_sent_intensity = -1.0
    while True:
        await asyncio.sleep(0.04)  # 25 Hz FFB updates
        now = time.monotonic()

        x_heavy = hub.gamepad.xinput_large
        x_light = hub.gamepad.xinput_small
        ac_heavy, ac_light = hub.ac_ffb.sample()

        if now < hub.test_ffb_until:
            heavy, light, source = 0.85, 0.65, "test"
        elif max(x_heavy, x_light) >= max(ac_heavy, ac_light) and max(x_heavy, x_light) > 0.02:
            heavy, light, source = x_heavy, x_light, "xinput"
        elif max(ac_heavy, ac_light) > 0.02:
            heavy, light, source = ac_heavy, ac_light, "ac"
        else:
            heavy, light, source = 0.0, 0.0, "idle"

        intensity = min(1.0, max(heavy, light * 0.85))
        hub.ffb_heavy = heavy
        hub.ffb_light = light
        hub.ffb_intensity = intensity
        hub.ffb_source = source

        # Send to phone when active or when transitioning cleanly back to 0
        should_send = intensity > 0.02 or last_sent_intensity > 0.02
        if should_send and hub.active_phone is not None:
            try:
                await hub.active_phone.send_text(
                    json.dumps(
                        {
                            "type": "ffb",
                            "heavy": round(heavy, 3),
                            "light": round(light, 3),
                            "intensity": round(intensity, 3),
                            "source": source,
                        }
                    )
                )
            except Exception:
                pass
            last_sent_intensity = intensity
            await hub.broadcast_monitors()
        elif not should_send:
            last_sent_intensity = 0.0


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Silence harmless Windows ProactorEventLoop WinError 10054 log noise when
    # a mobile browser refreshes or closes an HTTPS/WebSocket tab abruptly.
    loop = asyncio.get_running_loop()
    default_handler = loop.get_exception_handler()

    def _quiet_win_reset(ev_loop, context):
        exc = context.get("exception")
        if isinstance(exc, ConnectionResetError) and getattr(exc, "winerror", None) == 10054:
            return
        if default_handler is not None:
            default_handler(ev_loop, context)
        else:
            ev_loop.default_exception_handler(context)

    loop.set_exception_handler(_quiet_win_reset)

    watchdog_task = asyncio.create_task(_watchdog_loop())
    ffb_task = asyncio.create_task(_ffb_loop())

    async def _delayed_open_browser() -> None:
        await asyncio.sleep(0.7)
        try:
            webbrowser.open(hub.pc_url)
        except Exception:
            pass

    if hub.open_browser:
        asyncio.create_task(_delayed_open_browser())
    try:
        yield
    finally:
        watchdog_task.cancel()
        ffb_task.cancel()
        hub.ac_ffb.close()
        hub.gamepad.reset_neutral()


app = FastAPI(title="Assetto Corsa Mobile Tilt Wheel", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def serve_mobile() -> FileResponse:
    return FileResponse(STATIC_DIR / "mobile.html")


@app.get("/pc")
async def serve_pc_dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "pc.html")


@app.get("/api/info")
async def api_info() -> JSONResponse:
    hub.lan_ip = get_primary_lan_ip()
    return JSONResponse(
        {
            "phone_url": hub.phone_url,
            "pc_url": hub.pc_url,
            "lan_ip": hub.lan_ip,
            "port": hub.port,
            "connected": hub.active_phone is not None,
            "phone_ip": hub.phone_ip,
            "driver": hub.gamepad.status_dict(),
            "qr_svg": hub.make_qr_svg(),
        }
    )


@app.post("/api/test-ffb")
async def api_test_ffb() -> JSONResponse:
    """Trigger a brief 600ms test force-feedback rumble burst to the phone."""
    hub.test_ffb_until = time.monotonic() + 0.6
    return JSONResponse({"ok": True})


@app.websocket("/ws/controller")
async def ws_controller(websocket: WebSocket) -> None:
    await websocket.accept()

    # Replace any stale phone connection cleanly
    if hub.active_phone is not None and hub.active_phone is not websocket:
        try:
            await hub.active_phone.close(code=1000, reason="Replaced by new controller")
        except Exception:
            pass

    hub.active_phone = websocket
    hub.phone_ip = websocket.client.host if websocket.client else "unknown"
    hub.gamepad.reset_neutral()
    await websocket.send_text(
        json.dumps(
            {
                "type": "welcome",
                "driver": hub.gamepad.status_dict(),
            }
        )
    )
    await hub.broadcast_monitors(force=True)

    try:
        while True:
            raw = await websocket.receive_text()
            data = json.loads(raw)

            if data.get("type") == "ping":
                await websocket.send_text(
                    json.dumps({"type": "pong", "t": data.get("t", 0)})
                )
                continue

            if data.get("type") == "neutral":
                hub.gamepad.reset_neutral()
                await hub.broadcast_monitors(force=True)
                continue

            hub.gamepad.apply(data)
            hub.record_packet()

            if "ping_t" in data:
                await websocket.send_text(
                    json.dumps({"type": "pong", "t": data["ping_t"]})
                )

            await hub.broadcast_monitors()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        if hub.active_phone is websocket:
            hub.active_phone = None
            hub.phone_ip = None
            hub.packet_hz = 0.0
            hub.gamepad.reset_neutral()
            await hub.broadcast_monitors(force=True)


@app.websocket("/ws/monitor")
async def ws_monitor(websocket: WebSocket) -> None:
    await websocket.accept()
    hub.monitors.add(websocket)
    try:
        await websocket.send_text(json.dumps(hub.snapshot()))
        while True:
            # Keep connection alive; ignore any client messages
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        hub.monitors.discard(websocket)


def main() -> None:
    parser = argparse.ArgumentParser(description="AC_tilt — Assetto Corsa Mobile Tilt Controller Server")
    parser.add_argument("--port", type=int, default=8443, help="HTTPS port (default: 8443)")
    parser.add_argument("--open-browser", action="store_true", help="Open the PC dashboard in the default browser once ready")
    args = parser.parse_args()

    hub.port = args.port
    hub.open_browser = args.open_browser
    hub.lan_ip = get_primary_lan_ip()
    cert_path, key_path = ensure_tls_cert(CERT_DIR)
    hub.print_startup_banner()

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=args.port,
        ssl_certfile=str(cert_path),
        ssl_keyfile=str(key_path),
        log_level="warning",
    )


if __name__ == "__main__":
    main()
