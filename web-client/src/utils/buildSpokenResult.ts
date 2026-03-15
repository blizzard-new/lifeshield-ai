import type { WebAssistantResponse } from "../types";

type SpokenSource = Partial<Pick<WebAssistantResponse, "risk_level" | "summary" | "reasons" | "suggestions">>;

function ensureSentence(text: string): string {
  const cleaned = text.trim();
  if (!cleaned) {
    return "";
  }
  return /[。！？]$/.test(cleaned) ? cleaned : `${cleaned}。`;
}

function stripEnding(text: string): string {
  return text.trim().replace(/[。！？]+$/g, "");
}

function compact(text: string, maxLength = 52): string {
  const cleaned = stripEnding(text);
  if (cleaned.length <= maxLength) {
    return cleaned;
  }
  return `${cleaned.slice(0, maxLength)}…`;
}

function toRiskLead(result: SpokenSource): string {
  if (result.risk_level === "high") {
    return "這則內容看起來有較高風險，建議先不要點擊連結，也不要提供資料。";
  }
  if (result.risk_level === "medium") {
    return "這則內容有一些可疑之處，建議先暫停操作，先不要提供個人資料。";
  }
  return "目前看起來風險較低，但仍建議保持留意，不要急著提供個人資料。";
}

function pickTop(items: string[] | undefined, limit: number): string[] {
  if (!items?.length) {
    return [];
  }
  return items
    .map((item) => item.trim())
    .filter(Boolean)
    .slice(0, limit);
}

export function buildShortSpokenResult(result: SpokenSource | null | undefined): string {
  if (!result) {
    return "目前還沒有分析結果，請先完成分析。";
  }

  const summary = result.summary ? ensureSentence(`重點是：${compact(result.summary, 40)}`) : "";
  const topSuggestion = pickTop(result.suggestions, 1)[0];
  const suggestion = topSuggestion
    ? ensureSentence(topSuggestion.startsWith("建議") ? compact(topSuggestion, 40) : `建議您${compact(topSuggestion, 36)}`)
    : "如果不確定，可以先請家人一起幫忙確認。";

  return [toRiskLead(result), summary, suggestion].filter(Boolean).join("");
}

export function buildFullSpokenResult(result: SpokenSource | null | undefined): string {
  if (!result) {
    return "目前還沒有分析結果，請先完成分析。";
  }

  const reasons = pickTop(result.reasons, 2).map((reason) => compact(reason, 44));
  const suggestions = pickTop(result.suggestions, 2).map((suggestion) => compact(suggestion, 40));
  const summary = result.summary ? ensureSentence(`重點摘要：${compact(result.summary, 56)}`) : "";

  const reasonLine = reasons.length
    ? ensureSentence(`可能原因包括：${reasons.join("，以及")}`)
    : "目前沒有更多細節原因。";

  const suggestionLine = suggestions.length
    ? ensureSentence(`建議您：${suggestions.map((text, index) => `${index + 1}，${stripEnding(text)}`).join("；")}`)
    : "建議先不要點擊可疑連結，也不要提供驗證碼或個人資料。";

  return [toRiskLead(result), summary, reasonLine, suggestionLine, "如果不確定，可以請家人一起幫忙確認。"]
    .filter(Boolean)
    .join("");
}

