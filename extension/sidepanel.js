const KEY_LAST_RESULT = "lifeshield_last_result";
const KEY_LAST_ERROR = "lifeshield_last_error";
const KEY_RUNTIME_STATUS = "lifeshield_runtime_status";

const stateBox = document.getElementById("state-box");
const stateText = document.getElementById("state-text");
const resultContainer = document.getElementById("result-container");
const riskBadge = document.getElementById("risk-badge");
const riskScore = document.getElementById("risk-score");
const summary = document.getElementById("summary");
const reasonsList = document.getElementById("reasons-list");
const suggestionsList = document.getElementById("suggestions-list");
const aiSafetySection = document.getElementById("ai-safety-section");
const safeRepliesList = document.getElementById("safe-replies-list");
const nextActionsList = document.getElementById("next-actions-list");
const warningChecklistList = document.getElementById("warning-checklist");
const casesList = document.getElementById("cases-list");
const signalsRaw = document.getElementById("signals-raw");
const refreshBtn = document.getElementById("btn-refresh");

function clearChildren(element) {
  if (!element) {
    return;
  }
  while (element.firstChild) {
    element.removeChild(element.firstChild);
  }
}

function addListItems(element, items, emptyText) {
  if (!element) {
    return;
  }
  clearChildren(element);
  if (!items || !items.length) {
    const li = document.createElement("li");
    li.textContent = emptyText;
    li.className = "muted";
    element.appendChild(li);
    return;
  }
  items.forEach((item) => {
    const li = document.createElement("li");
    li.textContent = String(item);
    element.appendChild(li);
  });
}

function setRiskBadge(level) {
  const normalized = String(level || "low").toLowerCase();
  riskBadge.textContent = normalized.toUpperCase();
  riskBadge.className = `risk-badge ${normalized}`;
}

function showState(text, mode = "neutral") {
  stateBox.classList.remove("hidden");
  resultContainer.classList.add("hidden");
  stateText.textContent = text;
  stateText.className = mode === "danger" ? "danger" : mode === "ok" ? "ok" : "muted";
}

function showResult(record) {
  const result = record?.result || null;
  if (!result) {
    showState("No analysis result yet.");
    return;
  }
  stateBox.classList.add("hidden");
  resultContainer.classList.remove("hidden");

  setRiskBadge(result.risk_level);
  riskScore.textContent = `${Math.round(Number(result.risk_score || 0) * 100)}/100`;
  summary.textContent = result.summary || "No summary available.";

  addListItems(reasonsList, (result.reasons || []).slice(0, 6), "No reasons.");
  addListItems(suggestionsList, (result.suggestions || []).slice(0, 6), "No suggestions.");

  const shouldShowSafety = ["medium", "high"].includes(String(result.risk_level || "").toLowerCase());
  if (aiSafetySection) {
    if (shouldShowSafety) {
      aiSafetySection.classList.remove("hidden");
      addListItems(
        safeRepliesList,
        (result.safety_coach?.safe_reply_examples || []).slice(0, 3),
        "No safe reply examples."
      );
      addListItems(nextActionsList, (result.safety_coach?.next_actions || []).slice(0, 3), "No next actions.");
      const warningChecklist =
        (result.warning_checklist || []).length > 0
          ? (result.warning_checklist || []).slice(0, 5)
          : ["確認是否被要求離開平台。", "拒絕提供 OTP、卡號或銀行帳號。", "拒絕外部付款連結與可疑表單。"];
      addListItems(warningChecklistList, warningChecklist, "No warning checklist.");
    } else {
      aiSafetySection.classList.add("hidden");
    }
  }

  clearChildren(casesList);
  const cases = result.similar_cases || [];
  if (!cases.length) {
    const li = document.createElement("li");
    li.textContent = "No similar cases.";
    li.className = "muted";
    casesList.appendChild(li);
  } else {
    cases.forEach((item) => {
      const li = document.createElement("li");
      const pattern = item.pattern ? ` (${item.pattern})` : "";
      const advice = item.advice ? ` | Advice: ${item.advice}` : "";
      li.textContent = `${item.title || "Case"}${pattern} - ${item.snippet || ""}${advice}`.trim();
      casesList.appendChild(li);
    });
  }

  signalsRaw.textContent = JSON.stringify(result.signals || [], null, 2);
}

async function refreshPanel() {
  const data = await chrome.storage.local.get([KEY_LAST_RESULT, KEY_LAST_ERROR, KEY_RUNTIME_STATUS]);
  const runtimeStatus = data[KEY_RUNTIME_STATUS];
  const lastError = data[KEY_LAST_ERROR];
  if (runtimeStatus?.status === "loading") {
    showState(runtimeStatus.message || "Analyzing...", "neutral");
    return;
  }
  if (runtimeStatus?.status === "error" || lastError?.message) {
    showState(`Error: ${lastError?.message || runtimeStatus?.message || "Unknown error"}`, "danger");
    return;
  }
  showResult(data[KEY_LAST_RESULT]);
}

async function triggerAnalyze() {
  if (!refreshBtn) {
    return;
  }
  refreshBtn.disabled = true;
  refreshBtn.textContent = "Analyzing...";
  showState("Analyzing current page...");
  try {
    await chrome.runtime.sendMessage({ type: "LIFESHIELD_ANALYZE_CURRENT_PAGE", trigger: "sidepanel_button" });
  } finally {
    refreshBtn.disabled = false;
    refreshBtn.textContent = "Analyze";
    await refreshPanel();
  }
}

if (refreshBtn) {
  refreshBtn.addEventListener("click", triggerAnalyze);
}

chrome.storage.onChanged.addListener((changes, areaName) => {
  if (areaName !== "local") {
    return;
  }
  if (changes[KEY_LAST_RESULT] || changes[KEY_LAST_ERROR] || changes[KEY_RUNTIME_STATUS]) {
    refreshPanel();
  }
});

refreshPanel();
