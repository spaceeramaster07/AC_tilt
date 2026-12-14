# AC_tilt

Use your phone as a tilt steering wheel for **Assetto Corsa** over Wi-Fi — no app install needed on your phone.

## What It Does
- **Tilt to steer** by holding your phone sideways like a steering wheel
- **3 driving modes** you can switch anytime in Settings:
  - **Auto**: Just big Brake & Gas pads (for automatic gears)
  - **Simple**: Brake & Gas pads + big Shift `+` / `−` paddles + Handbrake
  - **Advanced**: Smooth touch sliders for Brake, Throttle, and Clutch + paddles + extra buttons (Camera, Lights, Reset, Pause)
- **Phone vibration (Force Feedback)** when you hit kerbs, gravel, tire slip, or crashes
- **Adjustable feel** right on your phone (steering angle, sensitivity, vibration strength, and one-tap recenter)

## How to Set Up

### 1. First-Time Setup (PC)
Make sure you have **Python** installed on Windows, then open a terminal in this folder and run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install fastapi "uvicorn[standard]" cryptography qrcode
$env:VGAMEPAD_SKIP_VIGEMBUS_INSTALL = "true"
.\.venv\Scripts\python.exe -m pip install vgamepad
```

Next, double-click **`install_driver.bat`** once to install the virtual Xbox controller driver.

### 2. Start Driving
1. Double-click **`start.bat`** on your PC — a dashboard with a QR code will open.
2. Make sure your phone and PC are on the **same Wi-Fi**.
3. Scan the QR code with your phone and open the link in Chrome.
4. On the browser warning page, tap **Advanced → Proceed**.
5. Hold your phone sideways, pick **Auto**, **Simple**, or **Advanced**, and tap **TAP TO DRIVE**.

### 3. In Assetto Corsa
- Select **Xbox 360 Controller** in Assetto Corsa's control settings.
- Steering, Gas, Brake, Shift paddles, and Handbrake work automatically.
- If using **Auto** mode, turn **Automatic Shifting** on in Assetto Corsa.
- Tap the wheel center on your phone anytime to recenter it.
