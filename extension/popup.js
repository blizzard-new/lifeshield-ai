const KEY_LAST_RESULT = "lifeshield_last_result";
const KEY_LAST_ERROR = "lifeshield_last_error";
const KEY_BACKEND_STATUS = "lifeshield_backend_status";
const KEY_RUNTIME_STATUS = "lifeshield_runtime_status";

const backendStatusEl = document.getElementById("backend-status");
const summaryEl = document.getElementById("last-summary");
const metaEl = document.getElementById("last-meta");
const analyzeBtn = document.getElementById("btn-analyze");
const openPanelBtn = document.getElementById("btn-open-panel");

function formatTime(iso) {
  if (!iso) {
    return "";
  }
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return "";
  }
}

function setBackendStatus(status) {
  if (!backendStatusEl) {
    return;
  }
  if (!status) {
    backendStatusEl.textContent = "Unknown";
    backendStatusEl.className = "status neutral";
    return;
  }
  backendStatusEl.textContent = status.message || (status.ok ? "Connected" : "Disconnected");
  backendStatusEl.className = `status ${status.ok ? "ok" : "danger"}`;
}

function setLastResult(record, runtimeStatus, lastError) {
  if (!summaryEl || !metaEl) {
    return;
  }
  if (runtimeStatus?.status === "loading") {
    summaryEl.textContent = "Analyzing current page...";
    metaEl.textContent = runtimeStatus.message || "";
    return;
  }
  if (lastError?.message) {
    summaryEl.textContent = `Error: ${lastError.message}`;
    metaEl.textContent = `At ${formatTime(lastError.at)}`;
    return;
  }
  if (!record || !record.result) {
    summaryEl.textContent = "No analysis yet.";
    metaEl.textContent = "";
    return;
  }
  const result = record.result;
  const score = Math.round(Number(result.risk_score || 0) * 100);
  summaryEl.textContent = result.summary || "Analysis completed.";
  metaEl.textContent = `${String(result.risk_level || "low").toUpperCase()} | ${score}/100 | ${formatTime(record.captured_at)}`;
}

async function refreshUI() {
  const data = await chrome.storage.local.get([KEY_LAST_RESULT, KEY_BACKEND_STATUS, KEY_RUNTIME_STATUS, KEY_LAST_ERROR]);
  setBackendStatus(data[KEY_BACKEND_STATUS]);
  setLastResult(data[KEY_LAST_RESULT], data[KEY_RUNTIME_STATUS], data[KEY_LAST_ERROR]);
}

async function checkBackend() {
  try {
    const response = await chrome.runtime.sendMessage({ type: "LIFESHIELD_CHECK_BACKEND" });
    if (response?.status) {
      setBackendStatus(response.status);
    }
  } catch (_error) {
    setBackendStatus({ ok: false, message: "Cannot reach background worker." });
  }
}

async function analyzeCurrentPage() {
  if (!analyzeBtn) {
    return;
  }
  analyzeBtn.disabled = true;
  analyzeBtn.textContent = "Analyzing...";
  try {
    await chrome.runtime.sendMessage({
      type: "LIFESHIELD_ANALYZE_CURRENT_PAGE",
      trigger: "popup_button",
    });
  } finally {
    analyzeBtn.disabled = false;
    analyzeBtn.textContent = "Analyze Current Page";
    await refreshUI();
  }
}

async function openSidePanel() {
  await chrome.runtime.sendMessage({ type: "LIFESHIELD_OPEN_PANEL" });
}

if (analyzeBtn) {
  analyzeBtn.addEventListener("click", analyzeCurrentPage);
}
if (openPanelBtn) {
  openPanelBtn.addEventListener("click", openSidePanel);
}

chrome.storage.onChanged.addListener((changes, areaName) => {
  if (areaName !== "local") {
    return;
  }
  if (changes[KEY_LAST_RESULT] || changes[KEY_BACKEND_STATUS] || changes[KEY_RUNTIME_STATUS] || changes[KEY_LAST_ERROR]) {
    refreshUI();
  }
});

refreshUI();
checkBackend();
