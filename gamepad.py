"""Virtual Xbox 360 gamepad bridge for Assetto Corsa via ViGEmBus (vgamepad).

Falls back cleanly to preview/simulation mode if ViGEmBus is not yet installed,
so the phone UI and PC dashboard can still be tested immediately.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path
import threading
import time
from typing import Any, Dict, List, Optional, Tuple


# ---- Windows DirectInput Hardware ScanCode Keyboard Sender ----
# Assetto Corsa uses DirectInput scan codes for native shortcuts (F1, L, Esc, Ctrl+O).
_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_SCANCODE = 0x0008

# PS/2 Set-1 Hardware Scan Codes
_SC_ESC = 0x01
_SC_O = 0x18
_SC_LCTRL = 0x1D
_SC_L = 0x26
_SC_F1 = 0x3B


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


def _send_scancode(scan: int, key_up: bool = False) -> None:
    user32 = getattr(ctypes, "windll", None)
    if user32 is None:
        return
    flags = _KEYEVENTF_SCANCODE | (_KEYEVENTF_KEYUP if key_up else 0)
    inp = _INPUT(
        type=_INPUT_KEYBOARD,
        union=_INPUT_UNION(ki=_KEYBDINPUT(0, scan, flags, 0, 0)),
    )
    user32.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))


def _tap_scancode_combo(scancodes: Tuple[int, ...], hold_sec: float = 0.05) -> None:
    """Press and release a hardware scan-code key or chord asynchronously."""
    def _worker() -> None:
        try:
            for sc in scancodes:
                _send_scancode(sc, key_up=False)
                time.sleep(0.01)
            time.sleep(hold_sec)
            for sc in reversed(scancodes):
                _send_scancode(sc, key_up=True)
                time.sleep(0.01)
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()


# Native Assetto Corsa keyboard shortcuts for the 4 sim action buttons
_AC_SHORTCUTS: Dict[str, Tuple[int, ...]] = {
    "camera": (_SC_F1,),          # F1 -> Cycle driving cameras
    "lights": (_SC_L,),           # L  -> Toggle headlights
    "reset": (_SC_LCTRL, _SC_O),  # Ctrl+O -> Restart session / reset car
    "pause": (_SC_ESC,),          # Esc -> Open/close pause menu
}


@dataclass
class ControlState:
    steering: float = 0.0      # -1.0 (full left) .. +1.0 (full right)
    throttle: float = 0.0      # 0.0 .. 1.0
    brake: float = 0.0         # 0.0 .. 1.0
    clutch: float = 0.0        # 0.0 .. 1.0
    shift_up: bool = False
    shift_down: bool = False
    handbrake: bool = False
    camera: bool = False
    lights: bool = False
    pause: bool = False
    reset: bool = False
    raw_angle: float = 0.0     # Degrees from center (for UI display)
    mode: str = "simple"       # "auto", "simple", or "advanced"
    updated_at: float = field(default_factory=time.monotonic)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "steering": round(self.steering, 4),
            "throttle": round(self.throttle, 4),
            "brake": round(self.brake, 4),
            "clutch": round(self.clutch, 4),
            "shift_up": self.shift_up,
            "shift_down": self.shift_down,
            "handbrake": self.handbrake,
            "camera": self.camera,
            "lights": self.lights,
            "pause": self.pause,
            "reset": self.reset,
            "raw_angle": round(self.raw_angle, 1),
            "mode": self.mode,
        }


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


class VirtualWheelGamepad:
    """Maps phone tilt-wheel controls to a virtual Xbox 360 XInput controller."""

    def __init__(self) -> None:
        self.state = ControlState()
        self.driver_ready = False
        self.driver_error: Optional[str] = None
        self.driver_msi_path: Optional[str] = None
        self._vg: Any = None
        self._gamepad: Any = None
        self._button_map: Dict[str, Any] = {}
        # Live XInput rumble motors reported by Windows/games (0.0..1.0)
        self.xinput_large: float = 0.0
        self.xinput_small: float = 0.0
        # Track previous states of AC shortcut buttons for rising-edge key taps
        self._prev_shortcuts: Dict[str, bool] = {k: False for k in _AC_SHORTCUTS}
        self._init_driver()

    def _find_bundled_msi(self) -> Optional[str]:
        candidates = [
            Path(__file__).parent
            / ".venv"
            / "Lib"
            / "site-packages"
            / "vgamepad"
            / "win"
            / "vigem"
            / "install"
            / "x64"
            / "ViGEmBusSetup_x64.msi",
        ]
        for path in candidates:
            if path.exists():
                return str(path)
        return None

    def _init_driver(self) -> None:
        self.driver_msi_path = self._find_bundled_msi()
        try:
            import vgamepad as vg

            self._vg = vg
            self._gamepad = vg.VX360Gamepad()
            self._button_map = {
                "shift_up": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
                "shift_down": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
                "handbrake": vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
                "clutch_btn": vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
                "camera": vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
                "lights": vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
                "pause": vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
                "reset": vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
            }
            self.driver_ready = True
            self.driver_error = None
            self._register_rumble_callback()
            self.reset_neutral()
        except Exception as exc:
            self.driver_ready = False
            self.driver_error = str(exc)
            self._gamepad = None

    def _register_rumble_callback(self) -> None:
        if not self._gamepad:
            return

        def _on_rumble(client, target, large_motor, small_motor, led_number, user_data):
            self.xinput_large = _clamp(float(large_motor) / 255.0, 0.0, 1.0)
            self.xinput_small = _clamp(float(small_motor) / 255.0, 0.0, 1.0)

        try:
            self._gamepad.register_notification(callback_function=_on_rumble)
        except Exception:
            # Rumble notifications are optional; keep controller working even if unavailable
            pass

    def apply(self, payload: Dict[str, Any]) -> ControlState:
        """Apply incoming controller state from phone and flush to virtual gamepad."""
        s = self.state
        s.steering = _clamp(float(payload.get("steering", 0.0)), -1.0, 1.0)
        s.throttle = _clamp(float(payload.get("throttle", 0.0)), 0.0, 1.0)
        s.brake = _clamp(float(payload.get("brake", 0.0)), 0.0, 1.0)
        s.clutch = _clamp(float(payload.get("clutch", 0.0)), 0.0, 1.0)
        s.shift_up = bool(payload.get("shift_up", False))
        s.shift_down = bool(payload.get("shift_down", False))
        s.handbrake = bool(payload.get("handbrake", False))
        s.camera = bool(payload.get("camera", False))
        s.lights = bool(payload.get("lights", False))
        s.pause = bool(payload.get("pause", False))
        s.reset = bool(payload.get("reset", False))

        # Trigger native Assetto Corsa keyboard shortcuts on button rising edge
        shortcut_now = {
            "camera": s.camera,
            "lights": s.lights,
            "reset": s.reset,
            "pause": s.pause,
        }
        for name, pressed in shortcut_now.items():
            if pressed and not self._prev_shortcuts[name]:
                _tap_scancode_combo(_AC_SHORTCUTS[name])
            self._prev_shortcuts[name] = pressed
        s.raw_angle = float(payload.get("raw_angle", 0.0))
        mode = str(payload.get("mode", s.mode))
        if mode in ("auto", "simple", "advanced"):
            s.mode = mode
        s.updated_at = time.monotonic()

        self._flush_to_hardware()
        return s

    def reset_neutral(self) -> None:
        """Return all axes and buttons to safe neutral state."""
        self.state = ControlState(mode=self.state.mode, updated_at=time.monotonic())
        self._prev_shortcuts = {k: False for k in _AC_SHORTCUTS}
        if self.driver_ready and self._gamepad is not None:
            self._gamepad.reset()
            self._gamepad.update()

    def _flush_to_hardware(self) -> None:
        if not self.driver_ready or self._gamepad is None:
            return

        gp = self._gamepad
        s = self.state

        # Axes:
        # Left Stick X -> Steering (-1.0..+1.0)
        # Right Trigger -> Throttle (0.0..1.0)
        # Left Trigger  -> Brake (0.0..1.0)
        # Right Stick Y -> Analog Clutch (0.0..1.0)
        gp.left_joystick_float(x_value_float=s.steering, y_value_float=0.0)
        gp.right_trigger_float(value_float=s.throttle)
        gp.left_trigger_float(value_float=s.brake)
        gp.right_joystick_float(x_value_float=0.0, y_value_float=s.clutch)

        # Digital buttons
        button_states = {
            "shift_up": s.shift_up,
            "shift_down": s.shift_down,
            "handbrake": s.handbrake,
            "clutch_btn": s.clutch >= 0.5,
            "camera": s.camera,
            "lights": s.lights,
            "pause": s.pause,
            "reset": s.reset,
        }
        for name, pressed in button_states.items():
            btn = self._button_map[name]
            if pressed:
                gp.press_button(button=btn)
            else:
                gp.release_button(button=btn)

        gp.update()

    def status_dict(self) -> Dict[str, Any]:
        return {
            "driver_ready": self.driver_ready,
            "driver_error": self.driver_error,
            "driver_msi_available": self.driver_msi_path is not None,
        }
