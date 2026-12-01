// Cache dashboard elements so updates can reuse the same DOM references.
const statusBadge = document.querySelector("#status-badge");
const statusLabel = document.querySelector("#status-label");
const lastEvent = document.querySelector("#last-event");
const countdownWrap = document.querySelector("#countdown-wrap");
const countdown = document.querySelector("#countdown");
const panel = document.querySelector(".verification-panel");
const panelTitle = document.querySelector("#panel-title");
const panelKicker = document.querySelector(".panel-kicker");
const panelDescription = document.querySelector("#panel-description");
const pinForm = document.querySelector("#pin-form");
const pinInputs = [...document.querySelectorAll("#pin-inputs input")];
const pinGroup = document.querySelector("#pin-inputs");
const pinError = document.querySelector("#pin-error");
const submitButton = document.querySelector("#submit-button");
const successPanel = document.querySelector("#success-panel");
const resetButton = document.querySelector("#reset-button");
const activityBody = document.querySelector("#activity-body");
const simulateButton = document.querySelector("#simulate-button");
const debugMessage = document.querySelector("#debug-message");

// Track the current server state, countdown deadline, request status and history cache.
let current = { status: "IDLE" };
let countdownDeadline = 0;
let busy = false;
let simulationEnabled = false;
let historyKey = "";

// Format server timestamps using the browser locale.
function formatTime(value) {
  if (!value) return "—";
  return new Intl.DateTimeFormat(undefined, {
    month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit"
  }).format(new Date(value));
}

// Show a PIN error, restart the shake animation and focus the first input.
function showError(message) {
  pinError.textContent = message;
  pinError.hidden = false;
  pinGroup.classList.remove("shake");
  void pinGroup.offsetWidth;
  pinGroup.classList.add("shake");
  pinInputs.forEach((input) => { input.value = ""; });
  pinInputs[0].focus();
}

// Render the dashboard from the latest backend state.
function updateView(data) {
  const changedEvent = data.id !== current.id || data.status !== current.status;
  current = data;
    // Use the server-provided remaining seconds with the browser monotonic clock.
    if (data.status === "PENDING") {
      countdownDeadline = performance.now()
      + Number(data.remainingSeconds || 0) * 1000;
    }
  const status = data.status;
  // Update the status badge and shared event information.
  statusBadge.dataset.status = status;
  document.querySelector(".success-check").hidden = status !== "VERIFIED";
  document.querySelector(".success-title").hidden = status !== "VERIFIED";
  document.querySelector(".success-copy").hidden = status !== "VERIFIED";
  statusLabel.textContent = status === "PENDING" ? "ALERT: VERIFICATION REQUIRED"
    : status === "VERIFIED" ? "VERIFIED / ALL-CLEAR" : status === "ALARM" ? "ALARM ACTIVE" : "SAFE";
  lastEvent.textContent = formatTime(data.timestamp);
  countdownWrap.hidden = status !== "PENDING";

  // Show the four-digit entry form while verification is pending.
  if (status === "PENDING") {
    panel.hidden = false;
    panel.classList.remove("is-verified");
    pinForm.hidden = false;
    successPanel.hidden = true;
    panelKicker.textContent = "VERIFICATION REQUIRED";
    panelTitle.innerHTML = "Enter your<br>access code";
    panelDescription.textContent = "Check your registered email for the four-digit code before the countdown expires.";
    pinInputs.forEach((input) => { input.disabled = busy; });
  // Show successful verification until the Pi acknowledges the event.
  } else if (status === "VERIFIED") {
    panel.hidden = false;
    panel.classList.add("is-verified");
    pinForm.hidden = true;
    successPanel.hidden = false;
    resetButton.hidden = !simulationEnabled;
    resetButton.textContent = "Reset demo to safe";
    panelKicker.textContent = "VERIFICATION COMPLETE";
    panelTitle.textContent = "System cleared";
    panelDescription.textContent = "Code verified. Waiting for the Raspberry Pi to acknowledge the all-clear.";
  // Show the alarm reason and the demo reset control when permitted.
  } else if (status === "ALARM") {
    panel.hidden = false;
    panel.classList.remove("is-verified");
    pinForm.hidden = true;
    successPanel.hidden = false;
    resetButton.hidden = !simulationEnabled;
    resetButton.textContent = "Reset demo alarm";
    panelKicker.textContent = "SECURITY ALERT";
    panelTitle.textContent = "Alarm active";
    panelDescription.textContent = "Reason: " + (data.lastResult || "UNKNOWN").replaceAll("_", " ");
  // Return to standby when no active verification exists.
  } else {
    panel.hidden = false;
    panel.classList.remove("is-verified");
    pinForm.hidden = true;
    successPanel.hidden = true;
    panelKicker.textContent = "STANDBY";
    panelTitle.textContent = "System is safe";
    if (data.lastResult === "EXPIRED") {
      panelDescription.textContent = "That verification code expired. Trigger the sensor again to request a new code.";
      statusBadge.dataset.status = "EXPIRED";
      statusLabel.textContent = "CODE EXPIRED";
    } else if (data.lastResult === "LOCKED") {
      panelDescription.textContent = "Too many incorrect attempts. Trigger the sensor again to request a new code.";
      statusBadge.dataset.status = "INVALID";
      statusLabel.textContent = "ATTEMPTS LOCKED";
    } else {
      panelDescription.textContent = "No active security event. The system is monitoring for a sensor trigger.";
    }
  }
  // Clear old input and errors when a new pending event arrives.
  if (changedEvent && status === "PENDING") {
    pinError.hidden = true;
    pinInputs.forEach((input) => { input.value = ""; input.disabled = false; });
  }
  if (changedEvent && status === "IDLE") {
    pinError.hidden = true;
  }
}


// Render the remaining countdown in minutes and seconds without going below zero.
function updateCountdown() {
  if (current.status !== "PENDING") return;

  const seconds = Math.max(
    0,
    Math.ceil((countdownDeadline - performance.now()) / 1000)
  );

  const minutes = Math.floor(seconds / 60);
  const remaining = seconds % 60;

  countdown.textContent =
    String(minutes).padStart(2, "0") + ":" +
    String(remaining).padStart(2, "0");
}



// Fetch fresh status and history; mark the status badge if the connection fails.
async function refreshStatus() {
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    if (!response.ok) throw new Error("Status request failed.");
    updateView(await response.json());
    await refreshHistory();
  } catch {
    statusLabel.textContent = "CONNECTION LOST";
    statusBadge.dataset.status = "INVALID";
  }
}

// Refresh the event table only when its contents change.
async function refreshHistory() {
  try {
    const response = await fetch("/api/history", { cache: "no-store" });
    if (!response.ok) return;
    const data = await response.json();
    const key = JSON.stringify(data.events);
    if (key === historyKey) return;
    historyKey = key;
    if (!data.events.length) {
      activityBody.innerHTML = '<tr><td class="empty-row" colspan="4">No events recorded yet.</td></tr>';
      return;
    }
    // Build activity rows and convert response times from milliseconds to seconds.
    activityBody.innerHTML = data.events.map((event) => {
      const responseTime = event.responseMs == null ? "—" : `${(event.responseMs / 1000).toFixed(1)}s`;
      return `<tr><td>#${event.id}</td><td>${formatTime(event.timestamp)}</td><td><span class="event-status" data-status="${event.status}">${event.status.replaceAll("_", " ")}</span></td><td>${responseTime}</td></tr>`;
    }).join("");
  } catch {
    // The main status view remains usable if the activity history is temporarily unavailable.
  }
}

// Move keyboard focus between the four PIN fields.
function moveFocus(index) {
  if (index >= 0 && index < pinInputs.length) pinInputs[index].focus();
}

// Support numeric input, automatic submission, keyboard navigation and pasted codes.
pinInputs.forEach((input, index) => {
  // Keep only one numeric digit in each field.
  input.addEventListener("input", () => {
    const digit = input.value.replace(/\D/g, "").slice(-1);
    input.value = digit;
    pinError.hidden = true;
    if (digit) {
      if (index < pinInputs.length - 1) moveFocus(index + 1);
      else pinForm.requestSubmit();
    }
  });
  // Allow users to navigate or correct digits with the keyboard.
  input.addEventListener("keydown", (event) => {
    if (event.key === "Backspace" && !input.value && index > 0) moveFocus(index - 1);
    if (event.key === "ArrowLeft") moveFocus(index - 1);
    if (event.key === "ArrowRight") moveFocus(index + 1);
  });
  // Distribute a pasted PIN across the four input boxes.
  input.addEventListener("paste", (event) => {
    const pasted = event.clipboardData.getData("text").replace(/\D/g, "").slice(0, 4);
    if (!pasted) return;
    event.preventDefault();
    pasted.split("").forEach((digit, digitIndex) => { pinInputs[digitIndex].value = digit; });
    if (pasted.length === 4) pinForm.requestSubmit();
    else moveFocus(pasted.length);
  });
});

// Submit the PIN asynchronously without reloading the dashboard.
pinForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const pin = pinInputs.map((input) => input.value).join("");
  if (pin.length !== 4 || busy) return;
  // Disable duplicate submissions until the request finishes.
  busy = true;
  submitButton.disabled = true;
  pinInputs.forEach((input) => { input.disabled = true; });
  pinError.hidden = true;
  try {
    // Send the PIN to the backend for validation rather than checking it in the browser.
    const response = await fetch("/api/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin })
    });
    const result = await response.json();
    // Display server validation errors and refresh state on expiry or lockout.
    if (!response.ok) {
      showError(result.message || result.error || "Verification failed.");
      if (result.reason === "LOCKED" || result.reason === "EXPIRED") await refreshStatus();
      return;
    }
    await refreshStatus();
    await refreshHistory();
  } catch {
    showError("Could not reach the verification service. Try again.");
  // Restore controls after the request completes or fails.
  } finally {
    busy = false;
    submitButton.disabled = false;
    if (current.status === "PENDING") pinInputs.forEach((input) => { input.disabled = false; });
  }
});

// Request a demo reset and refresh the displayed state.
resetButton.addEventListener("click", async () => {
  resetButton.disabled = true;
  try {
    const response = await fetch("/api/reset", {
      method: "POST",
      headers: { "X-Requested-With": "SentinelDashboard" }
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "System reset failed.");
    await refreshStatus();
    await refreshHistory();
  } catch (error) {
    window.alert(error.message);
  } finally {
    resetButton.disabled = false;
  }
});

// Send a simulated trigger for testing without the physical camera.
simulateButton.addEventListener("click", async () => {
  simulateButton.disabled = true;
  debugMessage.hidden = false;
  debugMessage.textContent = "Sending test trigger…";
  try {
    const response = await fetch("/api/simulate", { method: "POST" });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Simulation failed.");
    debugMessage.textContent = "Test trigger sent. Check the registered email for the code.";
    await refreshStatus();
  } catch (error) {
    debugMessage.textContent = error.message;
  } finally {
    simulateButton.disabled = false;
  }
});

// Load the server configuration to decide whether demo controls should be visible.
async function loadConfig() {
  try {
    const response = await fetch("/api/config", { cache: "no-store" });
    const config = await response.json();
    simulationEnabled = config.simulationEnabled;
    simulateButton.hidden = !simulationEnabled;
    resetButton.hidden = !simulationEnabled;
  } catch {
    simulateButton.hidden = true;
  }
}

// Initialize the dashboard and schedule periodic status and countdown refreshes.
loadConfig();
refreshStatus();
window.setInterval(refreshStatus, 2000);
window.setInterval(updateCountdown, 250);
