import { FormEvent, useState } from "react";
import { ResultCard } from "../components/ResultCard";
import { SeniorFriendlyFormCard } from "../components/SeniorFriendlyFormCard";
import { useI18n } from "../i18n";
import { analyzeText } from "../lib/api";
import { formatApiError } from "../lib/apiClient";
import { saveResult } from "../lib/resultStore";
import type { WebAssistantResponse } from "../types";

export function AnalyzeTextPage() {
  const { t } = useI18n();
  const [text, setText] = useState("");
  const [result, setResult] = useState<WebAssistantResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [usedExample, setUsedExample] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const payload = text.trim();
    if (!payload) {
      setError(t("errors.textRequired"));
      return;
    }

    setLoading(true);
    setError("");
    try {
      const next = await analyzeText(payload);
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
        title={t("analyzeText.title")}
        description={t("analyzeText.description")}
        helperText={t("analyzeText.helper")}
      >
        <form onSubmit={onSubmit} className="space-y-5">
          <label className="block text-2xl font-semibold text-stone-800" htmlFor="analysis-text">
            {t("analyzeText.inputLabel")}
          </label>
          <textarea
            id="analysis-text"
            value={text}
            onChange={(event) => setText(event.target.value)}
            rows={11}
            placeholder={t("analyzeText.placeholder")}
            className="w-full rounded-3xl border border-stone-300 bg-[#FFFCF8] px-6 py-5 text-lg leading-relaxed text-stone-800 outline-none placeholder:text-stone-500 focus:border-[#7E9C8D] focus:ring-4 focus:ring-[#D3E4DA]"
          />

          <div className="flex flex-wrap gap-4">
            <button
              type="button"
              className="rounded-2xl border border-stone-300 bg-white px-6 py-4 text-lg font-semibold text-stone-700 transition hover:bg-[#F8F3EB]"
              onClick={() => {
                setText(t("analyzeText.example"));
                setUsedExample(true);
                setError("");
              }}
            >
              {t("analyzeText.exampleButton")}
            </button>
            <button
              type="submit"
              disabled={loading}
              className="rounded-2xl border border-[#6C8A7A] bg-[#6C8A7A] px-8 py-4 text-lg font-semibold text-white transition hover:bg-[#5D7D6D] disabled:cursor-not-allowed disabled:opacity-70"
            >
              {loading ? t("common.loading") : t("analyzeText.submit")}
            </button>
            <button
              type="button"
              className="rounded-2xl border border-stone-300 bg-white px-6 py-4 text-lg font-semibold text-stone-700 transition hover:bg-[#F8F3EB]"
              onClick={() => {
                setText("");
                setError("");
                setResult(null);
                setUsedExample(false);
              }}
            >
              {t("analyzeText.reset")}
            </button>
          </div>
          {usedExample ? <p className="text-lg text-stone-600">{t("analyzeText.exampleTip")}</p> : null}
        </form>
      </SeniorFriendlyFormCard>

      {loading ? (
        <div className="rounded-2xl border border-[#D6E4DA] bg-[#EEF6F0] px-5 py-4 text-lg text-stone-700">{t("result.loading")}</div>
      ) : null}
      {error ? <p className="rounded-2xl border border-[#E8BBB4] bg-[#FFF1EF] px-5 py-4 text-lg text-[#8F453D]">{error}</p> : null}

      {!loading && !error && !result ? (
        <div className="rounded-2xl border border-dashed border-stone-300 bg-[#FAF7F2] px-5 py-5 text-lg text-stone-600">{t("analyzeText.empty")}</div>
      ) : null}

      {result ? <ResultCard result={result} /> : null}
    </div>
  );
}
