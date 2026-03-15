const DEFAULT_API_BASE_URL = "http://127.0.0.1:8000";
const ANALYZE_PAGE_PATH = "/api/web-assistant/analyze-page";
const KEY_LAST_RESULT = "lifeshield_last_result";
const KEY_LAST_ERROR = "lifeshield_last_error";
const KEY_BACKEND_STATUS = "lifeshield_backend_status";
const KEY_HISTORY = "lifeshield_history";
const KEY_SETTINGS = "lifeshield_settings";
const KEY_RUNTIME_STATUS = "lifeshield_runtime_status";
const MAX_HISTORY = 30;

function nowIso() {
  return new Date().toISOString();
}

async function getStorage(keys) {
  return chrome.storage.local.get(keys);
}

async function setStorage(values) {
  await chrome.storage.local.set(values);
}

async function getSettings() {
  const data = await getStorage([KEY_SETTINGS]);
  const settings = data[KEY_SETTINGS] || {};
  const apiBaseUrl = String(settings.apiBaseUrl || DEFAULT_API_BASE_URL).trim().replace(/\/+$/, "");
  return { apiBaseUrl };
}

async function setRuntimeStatus(status, message = "") {
  await setStorage({
    [KEY_RUNTIME_STATUS]: {
      status,
      message,
      updated_at: nowIso(),
    },
  });
}

async function getActiveTab() {
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tabs.length || !tabs[0].id) {
    throw new Error("No active tab.");
  }
  return tabs[0];
}

async function ensureContentScriptInjected(tabId) {
  try {
    await chrome.tabs.sendMessage(tabId, { type: "LIFESHIELD_PING" });
    return;
  } catch (_error) {
    await chrome.scripting.executeScript({
      target: { tabId },
      files: ["content.js"],
    });
  }
}

async function requestPageData(tabId) {
  await ensureContentScriptInjected(tabId);
  const response = await chrome.tabs.sendMessage(tabId, { type: "LIFESHIELD_GET_PAGE_DATA" });
  if (!response || !response.ok || !response.data) {
    throw new Error(response?.error || "Could not capture page content.");
  }
  return response.data;
}

async function postAnalyzePage(payload) {
  const { apiBaseUrl } = await getSettings();
  const endpoint = `${apiBaseUrl}${ANALYZE_PAGE_PATH}`;

  const response = await fetch(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    throw new Error(`Backend error (${response.status})`);
  }
  return response.json();
}

function buildAnalyzePayload(pageData) {
  const selectedText = String(pageData.selected_text || "").trim();
  const visibleText = String(pageData.visible_text || "").trim();
  const prioritizedVisible = selectedText ? visibleText.slice(0, 5000) : visibleText;

  return {
    url: pageData.url,
    title: pageData.title || "",
    selected_text: selectedText,
    visible_text: prioritizedVisible,
    meta: {
      platform: String(pageData.meta?.platform_hint || "general"),
      source: "extension",
      extra: {
        captured_at: pageData.meta?.captured_at || nowIso(),
        selected_text_priority: Boolean(selectedText),
        page_flags: pageData.meta?.page_flags || {},
        suspicious_words: Array.isArray(pageData.meta?.suspicious_words) ? pageData.meta.suspicious_words : [],
      },
    },
  };
}

async function appendHistory(entry) {
  const data = await getStorage([KEY_HISTORY]);
  const current = Array.isArray(data[KEY_HISTORY]) ? data[KEY_HISTORY] : [];
  const next = [entry, ...current].slice(0, MAX_HISTORY);
  await setStorage({ [KEY_HISTORY]: next });
}

async function openSidePanelForTab(tab) {
  if (!tab?.id) {
    return;
  }
  try {
    await chrome.sidePanel.setOptions({
      tabId: tab.id,
      path: "sidepanel.html",
      enabled: true,
    });
    if (typeof tab.windowId === "number") {
      await chrome.sidePanel.open({ windowId: tab.windowId });
    }
  } catch (_error) {
    // Side panel may not be available in older Chrome versions.
  }
}

async function analyzeCurrentPage(trigger = "manual") {
  const tab = await getActiveTab();
  await setRuntimeStatus("loading", "Analyzing current page...");
  await openSidePanelForTab(tab);

  try {
    const pageData = await requestPageData(tab.id);
    const payload = buildAnalyzePayload(pageData);
    const result = await postAnalyzePage(payload);

    const record = {
      captured_at: nowIso(),
      trigger,
      tab: {
        id: tab.id,
        title: tab.title || "",
        url: tab.url || "",
      },
      request: {
        url: payload.url,
        title: payload.title,
        selected_text: payload.selected_text,
      },
      result,
    };

    await setStorage({
      [KEY_LAST_RESULT]: record,
      [KEY_LAST_ERROR]: null,
      [KEY_BACKEND_STATUS]: { ok: true, checked_at: nowIso(), message: "Connected" },
    });
    await appendHistory(record);
    await setRuntimeStatus("idle", "Analysis complete.");
    return { ok: true, record };
  } catch (error) {
    const message = error instanceof Error ? error.message : "Analysis failed.";
    await setStorage({
      [KEY_LAST_ERROR]: { message, at: nowIso() },
      [KEY_BACKEND_STATUS]: { ok: false, checked_at: nowIso(), message },
    });
    await appendHistory({
      captured_at: nowIso(),
      trigger,
      tab: { id: tab.id, title: tab.title || "", url: tab.url || "" },
      error: message,
    });
    await setRuntimeStatus("error", message);
    return { ok: false, error: message };
  }
}

async function checkBackendConnection() {
  const { apiBaseUrl } = await getSettings();
  const url = `${apiBaseUrl}/openapi.json`;
  try {
    const response = await fetch(url, { method: "GET" });
    const ok = response.ok;
    const payload = {
      ok,
      checked_at: nowIso(),
      message: ok ? "Connected" : `Backend responded ${response.status}`,
    };
    await setStorage({ [KEY_BACKEND_STATUS]: payload });
    return payload;
  } catch (error) {
    const payload = {
      ok: false,
      checked_at: nowIso(),
      message: error instanceof Error ? error.message : "Network error",
    };
    await setStorage({ [KEY_BACKEND_STATUS]: payload });
    return payload;
  }
}

chrome.action.onClicked.addListener(async () => {
  await analyzeCurrentPage("action_click");
});

chrome.commands.onCommand.addListener(async (command) => {
  if (command === "analyze-current-page") {
    await analyzeCurrentPage("keyboard_command");
    return;
  }
  if (command === "open-lifeshield-panel") {
    const tab = await getActiveTab();
    await openSidePanelForTab(tab);
  }
});

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  (async () => {
    if (!message || typeof message !== "object") {
      sendResponse({ ok: false, error: "Invalid message." });
      return;
    }
    if (message.type === "LIFESHIELD_ANALYZE_CURRENT_PAGE") {
      const result = await analyzeCurrentPage(message.trigger || "popup_button");
      sendResponse(result);
      return;
    }
    if (message.type === "LIFESHIELD_OPEN_PANEL") {
      const tab = await getActiveTab();
      await openSidePanelForTab(tab);
      sendResponse({ ok: true });
      return;
    }
    if (message.type === "LIFESHIELD_CHECK_BACKEND") {
      const status = await checkBackendConnection();
      sendResponse({ ok: true, status });
      return;
    }
    sendResponse({ ok: false, error: "Unknown message type." });
  })().catch((error) => {
    sendResponse({
      ok: false,
      error: error instanceof Error ? error.message : "Unhandled background error.",
    });
  });
  return true;
});
