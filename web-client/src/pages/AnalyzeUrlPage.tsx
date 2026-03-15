import { FormEvent, useState } from "react";
import { ResultCard } from "../components/ResultCard";
import { SeniorFriendlyFormCard } from "../components/SeniorFriendlyFormCard";
import { useI18n } from "../i18n";
import { analyzeUrl } from "../lib/api";
import { formatApiError } from "../lib/apiClient";
import { saveResult } from "../lib/resultStore";
import type { WebAssistantResponse } from "../types";

function isValidUrl(value: string): boolean {
  try {
    const parsed = new URL(value);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

export function AnalyzeUrlPage() {
  const { t } = useI18n();
  const [url, setUrl] = useState("");
  const [result, setResult] = useState<WebAssistantResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const payload = url.trim();
    if (!isValidUrl(payload)) {
      setError(t("errors.invalidUrl"));
      return;
    }

    setLoading(true);
    setError("");
    try {
      const next = await analyzeUrl(payload);
      setResult(next);
      saveResult(next);
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-7">
      <SeniorFriendlyFormCard
        title={t("analyzeUrl.title")}
        description={t("analyzeUrl.description")}
        helperText={t("analyzeUrl.helper")}
      >
        <form onSubmit={onSubmit} className="space-y-5">
          <label className="block text-2xl font-semibold text-stone-800" htmlFor="analysis-url">
            {t("analyzeUrl.inputLabel")}
          </label>
          <input
            id="analysis-url"
            type="url"
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            placeholder={t("analyzeUrl.placeholder")}
            className="w-full rounded-3xl border border-stone-300 bg-[#FFFCF8] px-6 py-5 text-lg text-stone-800 outline-none placeholder:text-stone-500 focus:border-[#7E9C8D] focus:ring-4 focus:ring-[#D3E4DA]"
          />

          <div className="flex flex-wrap gap-4">
            <button
              type="submit"
              disabled={loading}
              className="rounded-2xl border border-[#6C8A7A] bg-[#6C8A7A] px-8 py-4 text-lg font-semibold text-white transition hover:bg-[#5D7D6D] disabled:cursor-not-allowed disabled:opacity-70"
            >
              {loading ? t("common.loading") : t("analyzeUrl.submit")}
            </button>
            <button
              type="button"
              className="rounded-2xl border border-stone-300 bg-white px-6 py-4 text-lg font-semibold text-stone-700 transition hover:bg-[#F8F3EB]"
              onClick={() => {
                setUrl("");
                setError("");
                setResult(null);
              }}
            >
              {t("analyzeUrl.reset")}
            </button>
          </div>
        </form>
      </SeniorFriendlyFormCard>

      {loading ? (
        <div className="rounded-2xl border border-[#D6E4DA] bg-[#EEF6F0] px-5 py-4 text-lg text-stone-700">{t("result.loading")}</div>
      ) : null}
      {error ? <p className="rounded-2xl border border-[#E8BBB4] bg-[#FFF1EF] px-5 py-4 text-lg text-[#8F453D]">{error}</p> : null}

      {!loading && !error && !result ? (
        <div className="rounded-2xl border border-dashed border-stone-300 bg-[#FAF7F2] px-5 py-5 text-lg text-stone-600">{t("analyzeUrl.empty")}</div>
      ) : null}

      {result ? <ResultCard result={result} /> : null}
    </div>
  );
}
