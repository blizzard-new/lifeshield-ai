import { t } from "../i18n";

const DEFAULT_API_BASE_URL = "http://127.0.0.1:8000";
const envApiBaseUrl = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim();

export const API_BASE_URL = envApiBaseUrl || DEFAULT_API_BASE_URL;

export class ApiError extends Error {
  status: number;
  statusText: string;
  detail?: string;

  constructor(message: string, options: { status: number; statusText: string; detail?: string }) {
    super(message);
    this.name = "ApiError";
    this.status = options.status;
    this.statusText = options.statusText;
    this.detail = options.detail;
  }
}

function resolveEndpoint(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const base = API_BASE_URL.endsWith("/") ? API_BASE_URL.slice(0, -1) : API_BASE_URL;
  return `${base}${normalizedPath}`;
}

async function extractErrorMessage(response: Response): Promise<string> {
  const fallback = response.statusText || t("errors.requestFailed");

  try {
    const data = (await response.json()) as { detail?: unknown; summary?: unknown; message?: unknown; error?: unknown };

    if (typeof data.detail === "string" && data.detail.trim()) return data.detail;
    if (Array.isArray(data.detail) && data.detail.length) return data.detail.map((item) => JSON.stringify(item)).join(", ");
    if (typeof data.summary === "string" && data.summary.trim()) return data.summary;
    if (typeof data.message === "string" && data.message.trim()) return data.message;
    if (typeof data.error === "string" && data.error.trim()) return data.error;
  } catch {
    // Ignore JSON parse failures and use fallback.
  }

  return fallback;
}

function statusLabel(status: number): string {
  if (status === 404) return t("errors.notFound");
  if (status === 422) return t("errors.validation");
  if (status >= 500) return t("errors.serverError");
  return t("errors.requestError");
}

export function formatApiError(error: unknown): string {
  if (error instanceof ApiError) {
    return `${statusLabel(error.status)} (${error.status}): ${error.message || t("errors.requestFailed")}`;
  }
  if (error instanceof Error) {
    if (error.message.toLowerCase().includes("failed to fetch")) {
      return `${t("errors.fetchFailed")} (${t("errors.requestFailed")})`;
    }
    return error.message;
  }
  return t("errors.unexpected");
}

export async function postJson<TResponse, TPayload>(path: string, payload: TPayload): Promise<TResponse> {
  const response = await fetch(resolveEndpoint(path), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const message = await extractErrorMessage(response);
    throw new ApiError(message, {
      status: response.status,
      statusText: response.statusText,
      detail: message,
    });
  }

  return (await response.json()) as TResponse;
}
