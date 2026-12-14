(() => {
  "use strict";

  const STORAGE_KEY = "ac_tilt_wheel_settings_v1";

  const DEFAULT_SETTINGS = {
    mode: "simple",         // "auto" | "simple" | "advanced"
    maxAngle: 55,           // degrees for full lock (25..90)
    gamma: 1.35,            // steering curve exponent (1.0..2.4)
    deadzone: 2,            // percent (0..15)
    smoothing: 25,          // percent (0..75)
    simpleRampMs: 140,      // ms ramp for Auto/Simple gas/brake (0..450)
    ffbEnabled: true,       // force feedback rumble vibration from AC / XInput
    ffbStrength: 80,        // percent (10..100)
    invertSteering: false,
    showClutch: false,
    showExtras: true,
    haptics: true,
  };

  let settings = loadSettings();

  function loadSettings() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
      return { ...DEFAULT_SETTINGS, ...saved };
    } catch {
      return { ...DEFAULT_SETTINGS };
    }
  }

  function saveSettings() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
    } catch {
      // ignore storage errors
    }
  }

  // ---- DOM References ----
  const $ = (id) => document.getElementById(id);

  const portraitOverlay = $("portrait-overlay");
  const startOverlay = $("start-overlay");
  const startStatus = $("start-status");
  const btnStartDrive = $("btn-start-drive");
  const btnIgnorePortrait = $("btn-ignore-portrait");

  const connDot = $("conn-dot");
  const connLabel = $("conn-label");
  const latencyLabel = $("latency-label");
  const driverPill = $("driver-pill");
  const btnModePill = $("btn-mode-pill");
  const btnRecenter = $("btn-recenter");
  const btnFullscreen = $("btn-fullscreen");
  const btnSettings = $("btn-settings");

  const wheelStage = $("wheel-stage");
  const wheelRotator = $("wheel-rotator");
  const angleVal = $("angle-val");
  const steerBarFill = $("steer-bar-fill");
  const steerPctLabel = $("steer-pct-label");
  const extraBar = $("extra-bar");

  // Simple pads
  const padBrake = $("pad-brake");
  const padThrottle = $("pad-throttle");
  const simpleBrakeFill = $("simple-brake-fill");
  const simpleThrottleFill = $("simple-throttle-fill");
  const simpleBrakePct = $("simple-brake-pct");
  const simpleThrottlePct = $("simple-throttle-pct");

  // Advanced sliders
  const sliderBrake = $("slider-brake");
  const sliderThrottle = $("slider-throttle");
  const clutchSliderWrap = $("clutch-slider-wrap");
  const brakeFill = $("brake-fill");
  const throttleFill = $("throttle-fill");
  const clutchFill = $("clutch-fill");
  const brakePct = $("brake-pct");
  const throttlePct = $("throttle-pct");
  const clutchPct = $("clutch-pct");
  const btnClutchDigital = $("btn-clutch-digital");

  // Settings elements
  const settingsModal = $("settings-modal");
  const settingsBackdrop = $("settings-backdrop");
  const btnCloseSettings = $("btn-close-settings");
  const btnSaveClose = $("btn-save-close");
  const btnResetDefaults = $("btn-reset-defaults");
  const previewSteerVal = $("preview-steer-val");
  const previewSteerFill = $("preview-steer-fill");
  const modeDesc = $("mode-desc");
  const groupSimpleRamp = $("group-simple-ramp");

  const setMaxAngle = $("set-max-angle");
  const valMaxAngle = $("val-max-angle");
  const setGamma = $("set-gamma");
  const valGamma = $("val-gamma");
  const setDeadzone = $("set-deadzone");
  const valDeadzone = $("val-deadzone");
  const setSmoothing = $("set-smoothing");
  const valSmoothing = $("val-smoothing");
  const setSimpleRamp = $("set-simple-ramp");
  const valSimpleRamp = $("val-simple-ramp");
  const setFfbStrength = $("set-ffb-strength");
  const valFfbStrength = $("val-ffb-strength");
  const btnTestFfb = $("btn-test-ffb");
  const setFfb = $("set-ffb");
  const setInvert = $("set-invert");
  const setClutch = $("set-clutch");
  const setExtras = $("set-extras");
  const setHaptics = $("set-haptics");

  const wheelSvg = wheelStage.querySelector(".wheel-svg");

  // ---- Runtime State ----
  let started = false;
  let ignorePortrait = false;
  let settingsOpen = false;
  let wakeLock = null;

  // Sensor state
  let sensorActive = false;
  let hasMotionSample = false;
  let rawTiltDeg = 0;        // Raw gravity roll angle in degrees (0° = true level landscape)
  let zeroOffsetDeg = 0;     // Optional manual fine-trim offset (0° = true horizon)
  let landscapeSide = 1;     // +1 = top-left (angle 90), -1 = top-right (angle 270)
  let smoothDeltaDeg = 0;
  let filtAx = 0;            // Vibration-filtered gravity X component
  let filtAy = 0;            // Vibration-filtered gravity Y component
  let ffbVibeEndAt = 0;      // Timestamp when current motor vibration burst finishes

  // Input state
  const simpleHeld = { throttle: false, brake: false };
  const analogValues = { throttle: 0, brake: 0, clutch: 0 };
  const activePointerAxes = new Map(); // pointerId -> { el, axis }

  const buttons = {
    shift_up: false,
    shift_down: false,
    handbrake: false,
    clutch_digital: false,
    camera: false,
    lights: false,
    pause: false,
    reset: false,
  };

  const output = {
    steering: 0,
    throttle: 0,
    brake: 0,
    clutch: 0,
    raw_angle: 0,
  };

  // WebSocket state
  let ws = null;
  let wsConnected = false;
  let reconnectTimer = null;
  let lastPingSentAt = 0;
  let rttMs = null;

  // Force Feedback (Rumble) state
  let ffbIntensity = 0;
  let ffbHeavy = 0;
  let ffbLight = 0;
  let ffbLastUpdatedAt = 0;
  let ffbWasVibrating = false;
  let ffbLastPulseAt = 0;

  // ---- Utility Helpers ----
  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function wrapAngle180(deg) {
    let a = ((deg + 180) % 360 + 360) % 360 - 180;
    return a;
  }

  function vibrate(ms = 14) {
    if (settings.haptics && !ffbWasVibrating && navigator.vibrate) {
      ffbVibeEndAt = Math.max(ffbVibeEndAt, performance.now() + ms);
      try {
        navigator.vibrate(ms);
      } catch {
        // ignore
      }
    }
  }

  function getScreenAngle() {
    if (screen.orientation && typeof screen.orientation.angle === "number") {
      return screen.orientation.angle;
    }
    if (typeof window.orientation === "number") {
      return ((window.orientation % 360) + 360) % 360;
    }
    return window.innerWidth >= window.innerHeight ? 90 : 0;
  }

  // ---- Orientation Check ----
  function checkOrientation() {
    const isPortrait = window.innerHeight > window.innerWidth;
    if (started && isPortrait && !ignorePortrait && !settingsOpen) {
      portraitOverlay.classList.remove("hidden");
    } else {
      portraitOverlay.classList.add("hidden");
    }
  }

  window.addEventListener("resize", checkOrientation);
  window.addEventListener("orientationchange", () => {
    zeroOffsetDeg = 0;
    smoothDeltaDeg = 0;
    setTimeout(checkOrientation, 120);
  });

  btnIgnorePortrait.addEventListener("click", () => {
    ignorePortrait = true;
    portraitOverlay.classList.add("hidden");
  });

  // ---- Apply Settings to UI ----
  function applySettingsToUI() {
    const isAuto = settings.mode === "auto";
    const isSimple = settings.mode === "simple";
    const isAdv = settings.mode === "advanced";

    document.body.classList.toggle("mode-auto", isAuto);
    document.body.classList.toggle("mode-simple", isSimple);
    document.body.classList.toggle("mode-advanced", isAdv);

    btnModePill.textContent = isAuto ? "AUTO" : isAdv ? "ADV" : "SIMPLE";
    groupSimpleRamp.classList.toggle("hidden", isAdv);

    // Clutch control: analog slider in Advanced, digital button in Simple, hidden in Auto
    clutchSliderWrap.classList.toggle("hidden", !(isAdv && settings.showClutch));
    btnClutchDigital.classList.toggle("hidden", !(isSimple && settings.showClutch));

    extraBar.classList.toggle("hidden", !settings.showExtras);

    // Sync start screen mode chips
    document.querySelectorAll("[data-start-mode]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.startMode === settings.mode);
    });

    // Sync settings drawer inputs
    document.querySelectorAll(".seg-btn[data-mode]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.mode === settings.mode);
    });
    if (isAuto) {
      modeDesc.textContent =
        "Auto (Very Simple): Automatic gears — just huge Brake & Gas pads for effortless driving.";
    } else if (isAdv) {
      modeDesc.textContent =
        "Advanced: Precision analog Throttle & Brake touch sliders, optional Clutch slider, and full sim controls.";
    } else {
      modeDesc.textContent =
        "Simple: Easy full-press Gas & Brake pads + large Gearshift paddles + Handbrake.";
    }

    setMaxAngle.value = String(settings.maxAngle);
    valMaxAngle.textContent = `${settings.maxAngle}°`;
    setGamma.value = String(settings.gamma);
    valGamma.textContent = Number(settings.gamma).toFixed(2);
    setDeadzone.value = String(settings.deadzone);
    valDeadzone.textContent = `${settings.deadzone}%`;
    setSmoothing.value = String(settings.smoothing);
    valSmoothing.textContent = `${settings.smoothing}%`;
    setSimpleRamp.value = String(settings.simpleRampMs);
    valSimpleRamp.textContent = settings.simpleRampMs === 0 ? "Instant" : `${settings.simpleRampMs} ms`;
    setFfbStrength.value = String(settings.ffbStrength);
    valFfbStrength.textContent = `${settings.ffbStrength}%`;
    setFfb.checked = Boolean(settings.ffbEnabled);
    setInvert.checked = Boolean(settings.invertSteering);
    setClutch.checked = Boolean(settings.showClutch);
    setExtras.checked = Boolean(settings.showExtras);
    setHaptics.checked = Boolean(settings.haptics);

    // Release pedals & hidden buttons when switching modes to prevent stuck input
    simpleHeld.throttle = false;
    simpleHeld.brake = false;
    analogValues.throttle = 0;
    analogValues.brake = 0;
    analogValues.clutch = 0;
    if (isAuto) {
      buttons.shift_up = false;
      buttons.shift_down = false;
      buttons.handbrake = false;
      buttons.clutch_digital = false;
    }
    padBrake.classList.remove("active");
    padThrottle.classList.remove("active");
  }

  // ---- Start Overlay Mode Picker ----
  document.querySelectorAll("[data-start-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      settings.mode = btn.dataset.startMode;
      saveSettings();
      applySettingsToUI();
    });
  });

  // ---- Wake Lock & Fullscreen ----
  async function requestWakeLock() {
    if (!("wakeLock" in navigator)) return;
    try {
      wakeLock = await navigator.wakeLock.request("screen");
    } catch {
      // ignored
    }
  }

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && started) {
      requestWakeLock();
    } else if (document.visibilityState === "hidden") {
      sendNeutral();
    }
  });

  async function toggleFullscreen() {
    try {
      if (!document.fullscreenElement) {
        await document.documentElement.requestFullscreen();
        if (screen.orientation && screen.orientation.lock) {
          screen.orientation.lock("landscape").catch(() => {});
        }
      } else {
        await document.exitFullscreen();
      }
    } catch {
      // fullscreen optional
    }
  }

  btnFullscreen.addEventListener("click", toggleFullscreen);

  // ---- Tilt Sensors (Gravity atan2 primary, DeviceOrientation fallback) ----
  // Always calibrated so TRUE LEVEL LANDSCAPE = 0° (straight ahead).
  // Filters ax/ay directly before atan2 so vibration-motor oscillations cancel
  // out cleanly instead of shaking the steering angle.
  function handleDeviceMotion(ev) {
    const acc = ev.accelerationIncludingGravity;
    if (!acc || acc.x == null || acc.y == null) return;

    const ax = acc.x;
    const ay = acc.y;
    const az = acc.z ?? 0;

    // Ignore when phone is lying flat horizontally (gravity all on Z axis)
    if (Math.hypot(ax, ay) < 2.2) return;

    const now = performance.now();
    const motorActive = now < ffbVibeEndAt + 60;

    // During vibration, reject extreme mechanical shock spikes (> 1.45g or < 0.55g)
    // and apply stronger vector smoothing to cancel symmetrical motor oscillations.
    const totalG = Math.hypot(ax, ay, az);
    if (!hasMotionSample) {
      filtAx = ax;
      filtAy = ay;
    } else if (motorActive && (totalG > 14.2 || totalG < 5.4)) {
      // Drop pure motor-spike outlier sample
      return;
    } else {
      const vecAlpha = motorActive ? 0.82 : 0.22;
      filtAx = vecAlpha * filtAx + (1 - vecAlpha) * ax;
      filtAy = vecAlpha * filtAy + (1 - vecAlpha) * ay;
    }

    const screenAngle = getScreenAngle();
    if (screenAngle === 90) {
      landscapeSide = 1;
    } else if (screenAngle === 270 || screenAngle === -90) {
      landscapeSide = -1;
    } else if (!hasMotionSample && Math.abs(filtAx) > 5.5 && Math.abs(filtAy) < 4.5) {
      // Auto-detect landscape side if browser hasn't updated screen.orientation.angle
      landscapeSide = filtAx >= 0 ? 1 : -1;
    }

    // Landscape-primary (top-left, side=+1): level => ax=+9.8, ay=0 => atan2(ay, ax) = 0°
    // Landscape-secondary (top-right, side=-1): level => ax=-9.8, ay=0 => atan2(-ay, -ax) = 0°
    const angleRad =
      landscapeSide === 1 ? Math.atan2(filtAy, filtAx) : Math.atan2(-filtAy, -filtAx);

    rawTiltDeg = (angleRad * 180) / Math.PI;
    hasMotionSample = true;
  }

  function handleDeviceOrientation(ev) {
    // Fallback only if DeviceMotion never fires
    if (hasMotionSample) return;
    if (ev.beta == null) return;

    const screenAngle = getScreenAngle();
    if (screenAngle === 270 || screenAngle === -90) {
      landscapeSide = -1;
    } else if (screenAngle === 90) {
      landscapeSide = 1;
    }

    // In landscape, beta = 0° when level, +/- when steering like a wheel
    rawTiltDeg = landscapeSide === 1 ? ev.beta : -ev.beta;
  }

  async function enableSensors() {
    if (sensorActive) return;

    if (typeof DeviceMotionEvent !== "undefined" && typeof DeviceMotionEvent.requestPermission === "function") {
      try {
        await DeviceMotionEvent.requestPermission();
      } catch {
        // user declined or unsupported
      }
    }
    if (typeof DeviceOrientationEvent !== "undefined" && typeof DeviceOrientationEvent.requestPermission === "function") {
      try {
        await DeviceOrientationEvent.requestPermission();
      } catch {
        // user declined or unsupported
      }
    }

    window.addEventListener("devicemotion", handleDeviceMotion, { passive: true });
    window.addEventListener("deviceorientation", handleDeviceOrientation, { passive: true });
    sensorActive = true;
  }

  function recenterSteering() {
    // Allow fine-trim within ±45° of true level landscape; otherwise snap back to true 0° horizon
    if (Math.abs(rawTiltDeg) <= 45) {
      zeroOffsetDeg = rawTiltDeg;
    } else {
      zeroOffsetDeg = 0;
    }
    smoothDeltaDeg = 0;
    vibrate(22);
    wheelStage.animate(
      [{ transform: "scale(0.95)" }, { transform: "scale(1)" }],
      { duration: 140, easing: "ease-out" }
    );
  }

  btnRecenter.addEventListener("click", recenterSteering);
  wheelStage.addEventListener("click", recenterSteering);

  // ---- Start Driving Flow ----
  btnStartDrive.addEventListener("click", async () => {
    started = true;
    startOverlay.classList.add("hidden");
    zeroOffsetDeg = 0;
    smoothDeltaDeg = 0;
    // Unlock Android Chrome vibration API on user gesture
    if (navigator.vibrate) {
      try {
        navigator.vibrate(25);
      } catch {}
    }
    await enableSensors();
    requestWakeLock();
    try {
      await document.documentElement.requestFullscreen();
      if (screen.orientation && screen.orientation.lock) {
        screen.orientation.lock("landscape").catch(() => {});
      }
    } catch {
      // fullscreen optional
    }
    setTimeout(() => {
      checkOrientation();
    }, 220);
  });

  // ---- Simple Mode Pedal Pads (Multi-touch Pointer Events) ----
  function bindSimplePad(el, key) {
    const activeIds = new Set();

    const press = (e) => {
      e.preventDefault();
      activeIds.add(e.pointerId);
      el.setPointerCapture?.(e.pointerId);
      simpleHeld[key] = true;
      el.classList.add("active");
      vibrate(10);
    };

    const release = (e) => {
      activeIds.delete(e.pointerId);
      if (activeIds.size === 0) {
        simpleHeld[key] = false;
        el.classList.remove("active");
      }
    };

    el.addEventListener("pointerdown", press);
    el.addEventListener("pointerup", release);
    el.addEventListener("pointercancel", release);
    el.addEventListener("lostpointercapture", release);
  }

  bindSimplePad(padThrottle, "throttle");
  bindSimplePad(padBrake, "brake");

  // ---- Advanced Mode Analog Sliders (Multi-touch Pointer Events) ----
  function updateAnalogFromPointer(el, axis, clientY) {
    const rect = el.getBoundingClientRect();
    // Bottom 10% = 0%, Top 10% = 100% for easy full-range reach
    const pad = rect.height * 0.08;
    const usable = Math.max(1, rect.height - pad * 2);
    const ratio = (rect.bottom - pad - clientY) / usable;
    analogValues[axis] = clamp(ratio, 0, 1);
  }

  function bindAnalogSlider(el, axis) {
    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      el.setPointerCapture?.(e.pointerId);
      activePointerAxes.set(e.pointerId, { el, axis });
      updateAnalogFromPointer(el, axis, e.clientY);
      vibrate(8);
    });

    el.addEventListener("pointermove", (e) => {
      const entry = activePointerAxes.get(e.pointerId);
      if (!entry || entry.axis !== axis) return;
      e.preventDefault();
      updateAnalogFromPointer(el, axis, e.clientY);
    });

    const endSlider = (e) => {
      const entry = activePointerAxes.get(e.pointerId);
      if (!entry || entry.axis !== axis) return;
      activePointerAxes.delete(e.pointerId);
      // Only reset axis if no other pointer is still on this slider
      let stillHeld = false;
      for (const v of activePointerAxes.values()) {
        if (v.axis === axis) {
          stillHeld = true;
          break;
        }
      }
      if (!stillHeld) {
        analogValues[axis] = 0;
      }
    };

    el.addEventListener("pointerup", endSlider);
    el.addEventListener("pointercancel", endSlider);
    el.addEventListener("lostpointercapture", endSlider);
  }

  bindAnalogSlider(sliderThrottle, "throttle");
  bindAnalogSlider(sliderBrake, "brake");
  bindAnalogSlider(clutchSliderWrap, "clutch");

  // ---- Digital Buttons (Paddles, Handbrake, Extras, Digital Clutch) ----
  document.querySelectorAll("[data-btn]").forEach((el) => {
    const key = el.dataset.btn;
    const activeIds = new Set();

    const press = (e) => {
      e.preventDefault();
      activeIds.add(e.pointerId);
      el.setPointerCapture?.(e.pointerId);
      buttons[key] = true;
      el.classList.add("active");
      vibrate(key.startsWith("shift_") ? 18 : 12);
    };

    const release = (e) => {
      activeIds.delete(e.pointerId);
      if (activeIds.size === 0) {
        buttons[key] = false;
        el.classList.remove("active");
      }
    };

    el.addEventListener("pointerdown", press);
    el.addEventListener("pointerup", release);
    el.addEventListener("pointercancel", release);
    el.addEventListener("lostpointercapture", release);
  });

  // ---- Settings Drawer ----
  function openSettings() {
    settingsOpen = true;
    settingsModal.classList.remove("hidden");
    settingsModal.setAttribute("aria-hidden", "false");
    // Release gas/brake while adjusting settings
    simpleHeld.throttle = false;
    simpleHeld.brake = false;
    analogValues.throttle = 0;
    analogValues.brake = 0;
  }

  function closeSettings() {
    settingsOpen = false;
    settingsModal.classList.add("hidden");
    settingsModal.setAttribute("aria-hidden", "true");
    checkOrientation();
  }

  btnSettings.addEventListener("click", openSettings);
  btnModePill.addEventListener("click", openSettings);
  btnCloseSettings.addEventListener("click", closeSettings);
  btnSaveClose.addEventListener("click", closeSettings);
  settingsBackdrop.addEventListener("click", closeSettings);

  document.querySelectorAll(".seg-btn[data-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      settings.mode = btn.dataset.mode;
      saveSettings();
      applySettingsToUI();
    });
  });

  setMaxAngle.addEventListener("input", () => {
    settings.maxAngle = Number(setMaxAngle.value);
    valMaxAngle.textContent = `${settings.maxAngle}°`;
    saveSettings();
  });

  setGamma.addEventListener("input", () => {
    settings.gamma = Number(setGamma.value);
    valGamma.textContent = settings.gamma.toFixed(2);
    saveSettings();
  });

  setDeadzone.addEventListener("input", () => {
    settings.deadzone = Number(setDeadzone.value);
    valDeadzone.textContent = `${settings.deadzone}%`;
    saveSettings();
  });

  setSmoothing.addEventListener("input", () => {
    settings.smoothing = Number(setSmoothing.value);
    valSmoothing.textContent = `${settings.smoothing}%`;
    saveSettings();
  });

  setSimpleRamp.addEventListener("input", () => {
    settings.simpleRampMs = Number(setSimpleRamp.value);
    valSimpleRamp.textContent = settings.simpleRampMs === 0 ? "Instant" : `${settings.simpleRampMs} ms`;
    saveSettings();
  });

  setFfbStrength.addEventListener("input", () => {
    settings.ffbStrength = Number(setFfbStrength.value);
    valFfbStrength.textContent = `${settings.ffbStrength}%`;
    saveSettings();
  });

  setFfb.addEventListener("change", () => {
    settings.ffbEnabled = setFfb.checked;
    if (!settings.ffbEnabled && navigator.vibrate) {
      try { navigator.vibrate(0); } catch {}
    }
    saveSettings();
  });

  btnTestFfb.addEventListener("click", () => {
    if (!navigator.vibrate) {
      btnTestFfb.textContent = "Unsupported";
      setTimeout(() => { btnTestFfb.textContent = "Test"; }, 1800);
      return;
    }
    const scale = clamp(settings.ffbStrength / 100, 0.25, 1);
    const p1 = Math.round(90 * scale);
    const p2 = Math.round(180 * scale);
    const p3 = Math.round(280 * scale);
    try {
      const ok = navigator.vibrate([p1, 55, p2, 55, p3]);
      if (!ok) {
        btnTestFfb.textContent = "Blocked";
        setTimeout(() => { btnTestFfb.textContent = "Test"; }, 1800);
      }
    } catch {
      // ignore
    }
  });

  setInvert.addEventListener("change", () => {
    settings.invertSteering = setInvert.checked;
    saveSettings();
  });

  setClutch.addEventListener("change", () => {
    settings.showClutch = setClutch.checked;
    saveSettings();
    applySettingsToUI();
  });

  setExtras.addEventListener("change", () => {
    settings.showExtras = setExtras.checked;
    saveSettings();
    applySettingsToUI();
  });

  setHaptics.addEventListener("change", () => {
    settings.haptics = setHaptics.checked;
    saveSettings();
  });

  btnResetDefaults.addEventListener("click", () => {
    settings = { ...DEFAULT_SETTINGS };
    saveSettings();
    applySettingsToUI();
  });

  // ---- WebSocket Connection ----
  function connectWebSocket() {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }

    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${proto}//${location.host}/ws/controller`;

    try {
      ws = new WebSocket(url);
    } catch {
      scheduleReconnect();
      return;
    }

    ws.onopen = () => {
      wsConnected = true;
      connDot.classList.add("online");
      connDot.classList.remove("offline");
      connLabel.textContent = "Connected";
      startStatus.textContent = "Connected to PC — Ready to drive!";
      startStatus.style.color = "#10d876";
    };

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "pong" && typeof msg.t === "number") {
          rttMs = Math.max(1, Math.round(performance.now() - msg.t));
          latencyLabel.textContent = `${rttMs} ms`;
        } else if (msg.type === "ffb") {
          ffbHeavy = clamp(Number(msg.heavy || 0), 0, 1);
          ffbLight = clamp(Number(msg.light || 0), 0, 1);
          ffbIntensity = clamp(Number(msg.intensity || 0), 0, 1);
          ffbLastUpdatedAt = performance.now();
        } else if (msg.type === "welcome" && msg.driver) {
          if (!msg.driver.driver_ready) {
            driverPill.textContent = "Preview Mode";
            driverPill.classList.remove("hidden");
          } else {
            driverPill.classList.add("hidden");
          }
        }
      } catch {
        // ignore
      }
    };

    ws.onclose = () => {
      wsConnected = false;
      connDot.classList.remove("online");
      connDot.classList.add("offline");
      connLabel.textContent = "Reconnecting...";
      latencyLabel.textContent = "-- ms";
      startStatus.textContent = "Reconnecting to PC...";
      startStatus.style.color = "#8b95a8";
      scheduleReconnect();
    };

    ws.onerror = () => {
      try {
        ws.close();
      } catch {
        // ignore
      }
    };
  }

  function scheduleReconnect() {
    if (reconnectTimer) return;
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null;
      connectWebSocket();
    }, 1200);
  }

  function sendNeutral() {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "neutral" }));
    }
  }

  // ---- Main 60Hz Control & Render Loop ----
  let lastFrameTime = performance.now();

  function updateSteeringBar(fillEl, steerVal) {
    const pct = Math.abs(steerVal) * 50;
    if (steerVal >= 0) {
      fillEl.style.left = "50%";
      fillEl.style.width = `${pct}%`;
    } else {
      fillEl.style.left = `${50 - pct}%`;
      fillEl.style.width = `${pct}%`;
    }
  }

  function tick(now) {
    const dtMs = Math.min(100, Math.max(1, now - lastFrameTime));
    lastFrameTime = now;

    // 1. Compute Steering
    let deltaDeg = wrapAngle180(rawTiltDeg - zeroOffsetDeg);
    if (settings.invertSteering) deltaDeg = -deltaDeg;

    const alpha = clamp(settings.smoothing / 100, 0, 0.85);
    smoothDeltaDeg = alpha * smoothDeltaDeg + (1 - alpha) * deltaDeg;

    const maxDeg = Math.max(15, settings.maxAngle);
    let norm = clamp(smoothDeltaDeg / maxDeg, -1, 1);

    const dz = clamp(settings.deadzone / 100, 0, 0.25);
    let curved = 0;
    if (Math.abs(norm) > dz) {
      const scaled = (Math.abs(norm) - dz) / (1 - dz);
      curved = Math.sign(norm) * Math.pow(scaled, settings.gamma);
    }

    output.steering = clamp(curved, -1, 1);
    output.raw_angle = smoothDeltaDeg;

    // 2. Compute Throttle / Brake / Clutch
    const useSimplePads = settings.mode === "simple" || settings.mode === "auto";
    if (useSimplePads) {
      const rampMs = settings.simpleRampMs;
      if (rampMs <= 0) {
        output.throttle = simpleHeld.throttle ? 1 : 0;
        output.brake = simpleHeld.brake ? 1 : 0;
      } else {
        const stepUp = dtMs / rampMs;
        const stepDown = dtMs / Math.max(40, rampMs * 0.45);
        output.throttle = simpleHeld.throttle
          ? Math.min(1, output.throttle + stepUp)
          : Math.max(0, output.throttle - stepDown);
        output.brake = simpleHeld.brake
          ? Math.min(1, output.brake + stepUp)
          : Math.max(0, output.brake - stepDown);
      }
      output.clutch = settings.mode === "simple" && buttons.clutch_digital ? 1 : 0;
    } else {
      output.throttle = analogValues.throttle;
      output.brake = analogValues.brake;
      output.clutch = settings.showClutch ? analogValues.clutch : 0;
    }

    // 2b. Force Feedback Vibration + Wheel Glow
    if (now - ffbLastUpdatedAt > 300) {
      ffbIntensity = 0;
      ffbHeavy = 0;
      ffbLight = 0;
    }

    // Continuous controller-style vibration (no choppy pulsing):
    // Turn motor on continuously while rumble is active (refreshing every 500ms
    // so it never cuts out mid-slide), and stop immediately when grip returns.
    // Higher ffbStrength lowers the trigger threshold so subtle slip/kerbs trigger too.
    const triggerThreshold = clamp(0.65 - (settings.ffbStrength / 100) * 0.5, 0.12, 0.6);
    const shouldRumble = settings.ffbEnabled && ffbIntensity >= triggerThreshold;

    if (wheelSvg) {
      if (shouldRumble) {
        const glowPx = Math.round(14 + ffbIntensity * 22);
        const glowColor = ffbHeavy >= ffbLight ? "rgba(255, 59, 92, 0.8)" : "rgba(255, 207, 51, 0.75)";
        wheelSvg.style.filter = `drop-shadow(0 0 ${glowPx}px ${glowColor})`;
      } else {
        wheelSvg.style.filter = "drop-shadow(0 12px 24px rgba(0, 0, 0, 0.55))";
      }
    }

    if (started && !settingsOpen && navigator.vibrate) {
      if (shouldRumble) {
        ffbVibeEndAt = now + 220;
        if (!ffbWasVibrating || now - ffbLastPulseAt >= 480) {
          ffbLastPulseAt = now;
          try {
            navigator.vibrate(750);
          } catch {}
          ffbWasVibrating = true;
        }
      } else if (ffbWasVibrating) {
        ffbWasVibrating = false;
        ffbVibeEndAt = now + 60;
        try {
          navigator.vibrate(0);
        } catch {}
      }
    }

    // 3. Update Cockpit Visuals
    const visualDeg = clamp(output.steering * 135, -135, 135);
    wheelRotator.setAttribute("transform", `rotate(${visualDeg.toFixed(1)} 130 130)`);

    const roundedAngle = Math.round(output.raw_angle);
    angleVal.textContent = `${roundedAngle > 0 ? "+" : ""}${roundedAngle}°`;

    const steerPct = Math.round(output.steering * 100);
    steerPctLabel.textContent = `${steerPct > 0 ? "+" : ""}${steerPct}%`;
    updateSteeringBar(steerBarFill, output.steering);

    if (settingsOpen) {
      previewSteerVal.textContent = `${steerPct > 0 ? "+" : ""}${steerPct}% (${roundedAngle}°)`;
      updateSteeringBar(previewSteerFill, output.steering);
    }

    // Pedal visual fills
    const tPct = Math.round(output.throttle * 100);
    const bPct = Math.round(output.brake * 100);
    const cPct = Math.round(output.clutch * 100);

    if (useSimplePads) {
      simpleThrottleFill.style.height = `${tPct}%`;
      simpleBrakeFill.style.height = `${bPct}%`;
      simpleThrottlePct.textContent = `${tPct}%`;
      simpleBrakePct.textContent = `${bPct}%`;
    } else {
      throttleFill.style.height = `${tPct}%`;
      brakeFill.style.height = `${bPct}%`;
      throttlePct.textContent = `${tPct}%`;
      brakePct.textContent = `${bPct}%`;
      if (settings.showClutch) {
        clutchFill.style.height = `${cPct}%`;
        clutchPct.textContent = `${cPct}%`;
      }
    }

    // 4. Send over WebSocket at ~60Hz when started & connected
    if (started && wsConnected && ws && ws.readyState === WebSocket.OPEN) {
      const allowManualGears = settings.mode !== "auto";
      const packet = {
        steering: settingsOpen ? 0 : Number(output.steering.toFixed(4)),
        throttle: settingsOpen ? 0 : Number(output.throttle.toFixed(3)),
        brake: settingsOpen ? 0 : Number(output.brake.toFixed(3)),
        clutch: settingsOpen ? 0 : Number(output.clutch.toFixed(3)),
        shift_up: !settingsOpen && allowManualGears && buttons.shift_up,
        shift_down: !settingsOpen && allowManualGears && buttons.shift_down,
        handbrake: !settingsOpen && allowManualGears && buttons.handbrake,
        camera: !settingsOpen && buttons.camera,
        lights: !settingsOpen && buttons.lights,
        pause: !settingsOpen && buttons.pause,
        reset: !settingsOpen && buttons.reset,
        raw_angle: Number(output.raw_angle.toFixed(1)),
        mode: settings.mode,
      };

      if (now - lastPingSentAt >= 600) {
        packet.ping_t = now;
        lastPingSentAt = now;
      }

      ws.send(JSON.stringify(packet));
    }

    requestAnimationFrame(tick);
  }

  // ---- Init ----
  applySettingsToUI();
  connectWebSocket();
  requestAnimationFrame(tick);
})();
