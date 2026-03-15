import type { WebAssistantResponse } from "../types";
import { postJson } from "./apiClient";

interface AnalyzePagePayload {
  url: string;
  title?: string;
  selected_text?: string;
  visible_text?: string;
  meta?: Record<string, unknown>;
}

export function analyzeText(text: string): Promise<WebAssistantResponse> {
  return postJson<WebAssistantResponse, { text: string }>("/api/web-assistant/analyze-text", { text });
}

export function analyzeUrl(url: string): Promise<WebAssistantResponse> {
  return postJson<WebAssistantResponse, { url: string }>("/api/web-assistant/analyze-url", { url });
}

export function analyzePage(payload: AnalyzePagePayload): Promise<WebAssistantResponse> {
  return postJson<WebAssistantResponse, AnalyzePagePayload>("/api/web-assistant/analyze-page", payload);
}

export function analyzeImage(imageBase64: string): Promise<WebAssistantResponse> {
  return postJson<WebAssistantResponse, { image_base64: string }>("/api/web-assistant/analyze-image", {
    image_base64: imageBase64,
  });
}
