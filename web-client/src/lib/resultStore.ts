import type { WebAssistantResponse } from "../types";

const KEY = "lifeshield:last_result";

export function saveResult(result: WebAssistantResponse): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(result));
  } catch {
    // no-op
  }
}

export function loadResult(): WebAssistantResponse | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    if (!raw) {
      return null;
    }
    return JSON.parse(raw) as WebAssistantResponse;
  } catch {
    return null;
  }
}
