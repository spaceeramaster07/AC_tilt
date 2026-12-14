"""Assetto Corsa Shared Memory Physics reader for native Force Feedback rumble.

Opens Windows shared memory 'Local\\acpmf_physics' read-only when Assetto Corsa
is running and computes tactile vibration intensity (0.0..1.0) from:
- Tire slip / drift / wheelspin
- Off-track gravel/grass (numberOfTyresOut)
- Kerb / bump suspension jolts & G-force impacts
- ABS lockup pulses & sharp steering FFB spikes
"""

from __future__ import annotations

import ctypes
from ctypes import c_float, c_int32, c_void_p
import math
import time
from typing import Tuple


class SPageFilePhysics(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("packetId", c_int32),
        ("gas", c_float),
        ("brake", c_float),
        ("fuel", c_float),
        ("gear", c_int32),
        ("rpms", c_int32),
        ("steerAngle", c_float),
        ("speedKmh", c_float),
        ("velocity", c_float * 3),
        ("accG", c_float * 3),
        ("wheelSlip", c_float * 4),
        ("wheelLoad", c_float * 4),
        ("wheelsPressure", c_float * 4),
        ("wheelAngularSpeed", c_float * 4),
        ("tyreWear", c_float * 4),
        ("tyreDirtyLevel", c_float * 4),
        ("tyreCoreTemperature", c_float * 4),
        ("camberRAD", c_float * 4),
        ("suspensionTravel", c_float * 4),
        ("drs", c_float),
        ("tc", c_float),
        ("heading", c_float),
        ("pitch", c_float),
        ("roll", c_float),
        ("cgHeight", c_float),
        ("carDamage", c_float * 5),
        ("numberOfTyresOut", c_int32),
        ("pitLimiterOn", c_int32),
        ("abs", c_float),
        ("kersCharge", c_float),
        ("kersInput", c_float),
        ("autoShifterOn", c_int32),
        ("rideHeight", c_float * 2),
        ("turboBoost", c_float),
        ("ballast", c_float),
        ("airDensity", c_float),
        ("airTemp", c_float),
        ("roadTemp", c_float),
        ("localAngularVelocity", c_float * 3),
        ("finalFF", c_float),
    ]


FILE_MAP_READ = 0x0004
_SHM_NAME = "Local\\acpmf_physics"
_STRUCT_SIZE = ctypes.sizeof(SPageFilePhysics)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


class ACPhysicsFFBReader:
    """Safely polls Assetto Corsa shared memory without creating new mappings."""

    def __init__(self) -> None:
        self._kernel32 = getattr(ctypes, "windll", None)
        if self._kernel32 is not None:
            self._kernel32 = self._kernel32.kernel32
            self._kernel32.OpenFileMappingW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
            self._kernel32.OpenFileMappingW.restype = c_void_p
            self._kernel32.MapViewOfFile.argtypes = [c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
            self._kernel32.MapViewOfFile.restype = c_void_p
            self._kernel32.UnmapViewOfFile.argtypes = [c_void_p]
            self._kernel32.UnmapViewOfFile.restype = ctypes.c_int
            self._kernel32.CloseHandle.argtypes = [c_void_p]
            self._kernel32.CloseHandle.restype = ctypes.c_int

        self._handle: int = 0
        self._view: int = 0
        self._last_open_attempt: float = 0.0
        self._last_packet_id: int = -1
        self._last_packet_change: float = 0.0
        self._prev_susp = [0.0, 0.0, 0.0, 0.0]
        self._prev_ff = 0.0
        self.ac_active: bool = False

    def _try_attach(self) -> bool:
        if self._view:
            return True
        if self._kernel32 is None:
            return False
        now = time.monotonic()
        if now - self._last_open_attempt < 2.0:
            return False
        self._last_open_attempt = now

        handle = self._kernel32.OpenFileMappingW(FILE_MAP_READ, 0, _SHM_NAME)
        if not handle:
            return False
        view = self._kernel32.MapViewOfFile(handle, FILE_MAP_READ, 0, 0, _STRUCT_SIZE)
        if not view:
            self._kernel32.CloseHandle(handle)
            return False

        self._handle = handle
        self._view = view
        return True

    def close(self) -> None:
        if self._kernel32 is None:
            return
        if self._view:
            self._kernel32.UnmapViewOfFile(self._view)
            self._view = 0
        if self._handle:
            self._kernel32.CloseHandle(self._handle)
            self._handle = 0
        self.ac_active = False

    def sample(self) -> Tuple[float, float]:
        """Return (heavy_rumble, light_rumble) in 0.0..1.0 from AC telemetry."""
        if not self._try_attach():
            self.ac_active = False
            return 0.0, 0.0

        try:
            data = SPageFilePhysics.from_address(self._view)
        except Exception:
            self.close()
            return 0.0, 0.0

        now = time.monotonic()
        pkt = int(data.packetId)
        if pkt != self._last_packet_id:
            self._last_packet_id = pkt
            self._last_packet_change = now

        # If AC is paused or in menus, packetId stops incrementing
        if (now - self._last_packet_change) > 0.35 or pkt <= 0:
            self.ac_active = False
            return 0.0, 0.0

        self.ac_active = True
        speed = abs(float(data.speedKmh))
        if speed < 5.0:
            self._prev_susp = [float(data.suspensionTravel[i]) for i in range(4)]
            self._prev_ff = float(data.finalFF)
            return 0.0, 0.0

        # 1. Off-track gravel/grass rumble
        tyres_out = int(data.numberOfTyresOut)
        offtrack = 0.0
        if tyres_out > 0:
            speed_factor = _clamp(speed / 70.0, 0.35, 1.0)
            offtrack = _clamp((0.35 + (tyres_out / 4.0) * 0.65) * speed_factor, 0.0, 0.95)

        # 2. Tire slip / drift / wheelspin (triggers cleanly on cornering slip & wheelspin)
        max_slip = max(abs(float(data.wheelSlip[i])) for i in range(4))
        slip_rumble = 0.0
        if max_slip > 0.45:
            slip_rumble = _clamp((max_slip - 0.45) / 2.2, 0.0, 0.9)

        # 3. Kerbs / bumps via suspension travel velocity
        susp_now = [float(data.suspensionTravel[i]) for i in range(4)]
        max_susp_delta = max(abs(susp_now[i] - self._prev_susp[i]) for i in range(4))
        self._prev_susp = susp_now
        kerb_rumble = _clamp((max_susp_delta - 0.0018) * 55.0, 0.0, 0.95)

        # 4. Steering Force Feedback load & sudden spikes (finalFF from AC physics)
        ff_now = float(data.finalFF)
        ff_spike = abs(ff_now - self._prev_ff)
        self._prev_ff = ff_now
        ff_load = _clamp((abs(ff_now) - 0.25) * 0.9, 0.0, 0.7)
        ff_rumble = max(ff_load, _clamp((ff_spike - 0.06) * 2.2, 0.0, 0.85))

        # 5. Impact / crash shock via G-forces
        g_mag = math.sqrt(
            float(data.accG[0]) ** 2
            + float(data.accG[1]) ** 2
            + float(data.accG[2]) ** 2
        )
        crash_rumble = _clamp((g_mag - 2.2) / 2.5, 0.0, 1.0)

        # 6. ABS pulse under braking
        abs_rumble = 0.6 if float(data.abs) > 0.02 and float(data.brake) > 0.2 else 0.0

        heavy = _clamp(max(crash_rumble, offtrack, kerb_rumble * 0.9), 0.0, 1.0)
        light = _clamp(max(slip_rumble, abs_rumble, ff_rumble, kerb_rumble * 0.6), 0.0, 1.0)
        return heavy, light
