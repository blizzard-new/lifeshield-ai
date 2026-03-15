export type RiskLevel = "low" | "medium" | "high";
export type RiskType = "scam" | "investment" | "job" | "shopping" | "unknown";
export type SignalType = "keyword" | "url" | "pattern" | "ocr" | "factcheck";

export interface NormalizedSignal {
  type: SignalType;
  label: string;
  score: number;
  evidence: string;
}

export interface SimilarCase {
  title: string;
  pattern?: string;
  snippet: string;
  advice?: string;
  source: "memory" | "retrieval";
}

export interface SafetyCoachReply {
  safe_reply_examples: string[];
  next_actions: string[];
}

export interface WebAssistantResponse {
  ok: boolean;
  risk_score: number;
  risk_level: RiskLevel;
  risk_type: RiskType;
  summary: string;
  signals: NormalizedSignal[];
  reasons: string[];
  suggestions: string[];
  similar_cases: SimilarCase[];
  safety_coach: SafetyCoachReply;
  warning_checklist: string[];
  raw: Record<string, unknown>;
}
