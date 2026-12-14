# AC_tilt

Turn your Android phone (or iPhone) into a low-latency Wi-Fi tilt steering wheel controller for **Assetto Corsa** on Windows, emulating a real **Xbox 360 Controller** via ViGEmBus with live Force Feedback rumble.

## Features
- **Gimbal-Lock-Free Landscape Tilt Steering**: Gravity-vector `atan2` math keeps true horizontal landscape at `0°` with one-tap fine Recenter (`◎ 0°`).
- **3 Switchable Control Modes** (switch live inside `⚙ Settings`, persisted on your phone):
  - **Auto**: Automatic gears — giant full-height **BRAKE** and **GAS** pads.
  - **Simple**: Full-press **BRAKE** & **GAS** pads (with configurable anti-wheelspin ramp) + large `1.5×` **SHIFT − / SHIFT +** paddles + **HB** handbrake.
  - **Advanced**: Precision **0–100% Analog Touch Sliders** for Brake, Throttle, and optional Clutch + large shift paddles + Handbrake + Cam / Lights / Reset / Pause.
- **Dual-Source Force Feedback Vibration**: Streams real rumble to your phone from both **Xbox 360 XInput FFB** and **Assetto Corsa Shared Memory (`Local\acpmf_physics`)** (kerbs, tire slip, off-track gravel, ABS, and impacts).
- **Tunable Feel**: Max tilt lock angle (`25°–90°`), Steering Gamma, Deadzone, Smoothing, Invert Steering, FFB strength slider + test button, Wake Lock, and Fullscreen.
- **PC Companion Dashboard** (`https://localhost:8443/pc`): Scannable QR code, live wheel/pedal/FFB telemetry, and a Test Rumble button.
- **Safety Failsafe**: Automatically centers steering and releases all pedals if Wi-Fi drops or the browser tab switches away.

## Setup

1. **Create a Python virtual environment & install dependencies**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install fastapi "uvicorn[standard]" cryptography qrcode
   $env:VGAMEPAD_SKIP_VIGEMBUS_INSTALL = "true"
   .\.venv\Scripts\python.exe -m pip install vgamepad
   ```

2. **Install the Virtual Xbox 360 Driver (One-Time)**
   - Double-click `install_driver.bat` to install the official Nefarius **ViGEmBus** driver.

3. **Run AC_tilt**
   - Double-click `start.bat` (or run `.\.venv\Scripts\python.exe server.py`).
   - Open the PC Dashboard at `https://localhost:8443/pc` or scan the QR code printed in the terminal.

4. **Connect Your Phone**
   - Connect your phone to the **same Wi-Fi** as your PC and scan the QR code (`https://<PC-IP>:8443`).
   - Tap **Advanced → Proceed** on the local self-signed HTTPS warning *(required by mobile browsers to unlock tilt sensors over LAN)*.
   - Hold your phone in landscape, choose **Auto**, **Simple**, or **Advanced**, and tap **TAP TO DRIVE**.

## Assetto Corsa Mapping
| Phone Control | Xbox 360 Output | Assetto Corsa Binding |
|---|---|---|
| Phone Tilt | Left Stick X | Steering |
| Gas / Throttle | Right Trigger (RT) | Throttle |
| Brake | Left Trigger (LT) | Brakes |
| Shift + / Shift − | RB / LB | Shift Up / Shift Down |
| HB | Button B | Handbrake |
| Clutch (optional) | Right Stick Y / Button A | Clutch |
| CAM / LIGHTS / RESET / PAUSE | Y / X / Back / Start | Camera / Headlights / Reset / Pause |

**Recommended AC Settings**: Set Assetto Corsa's own steering Filter to `0%`, Gamma to `1.0`, and Steering Speed to `100%`, then tune feel directly in your phone's `⚙ Settings` drawer.
