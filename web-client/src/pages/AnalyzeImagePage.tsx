import { ChangeEvent, FormEvent, useEffect, useState } from "react";
import { ResultCard } from "../components/ResultCard";
import { SeniorFriendlyFormCard } from "../components/SeniorFriendlyFormCard";
import { t as translate, useI18n } from "../i18n";
import { analyzeImage } from "../lib/api";
import { formatApiError } from "../lib/apiClient";
import { saveResult } from "../lib/resultStore";
import type { WebAssistantResponse } from "../types";

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const value = String(reader.result || "");
      const base64 = value.includes(",") ? value.split(",", 2)[1] : value;
      resolve(base64);
    };
    reader.onerror = () => reject(new Error(translate("errors.fileReadFailed")));
    reader.readAsDataURL(file);
  });
}

export function AnalyzeImagePage() {
  const { t } = useI18n();
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<WebAssistantResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [previewUrl, setPreviewUrl] = useState("");

  useEffect(() => {
    if (!file) {
      setPreviewUrl("");
      return;
    }
    const objectUrl = URL.createObjectURL(file);
    setPreviewUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [file]);

  function onSelectFile(event: ChangeEvent<HTMLInputElement>) {
    const next = event.target.files?.[0];
    setFile(next ?? null);
    setResult(null);
    setError("");
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) {
      setError(t("errors.imageRequired"));
      return;
    }

    setLoading(true);
    setError("");
    try {
      const base64 = await fileToBase64(file);
      const next = await analyzeImage(base64);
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
        title={t("analyzeScreenshot.title")}
        description={t("analyzeScreenshot.description")}
        helperText={t("analyzeScreenshot.helper")}
      >
        <form onSubmit={onSubmit} className="space-y-5">
          <p className="text-2xl font-semibold text-stone-800">{t("analyzeScreenshot.inputLabel")}</p>

          <input id="analysis-image" type="file" accept="image/*" onChange={onSelectFile} className="sr-only" />
          <label
            htmlFor="analysis-image"
            className="flex min-h-[220px] cursor-pointer flex-col items-center justify-center gap-3 rounded-3xl border-2 border-dashed border-stone-300 bg-[#FFFCF8] px-6 py-8 text-center transition hover:bg-[#F8F3EB]"
          >
            <span className="text-2xl font-semibold text-stone-700">{t("analyzeScreenshot.uploadTitle")}</span>
            <span className="text-lg leading-relaxed text-stone-600">{t("analyzeScreenshot.uploadHint")}</span>
          </label>

          {previewUrl ? (
            <div className="overflow-hidden rounded-3xl border border-stone-200 bg-white p-3">
              <img src={previewUrl} alt={t("analyzeScreenshot.previewAlt")} className="max-h-[420px] w-full rounded-2xl object-contain" />
            </div>
          ) : null}

          <div className="flex flex-wrap gap-4">
            <button
              type="submit"
              disabled={loading}
              className="rounded-2xl border border-[#6C8A7A] bg-[#6C8A7A] px-8 py-4 text-lg font-semibold text-white transition hover:bg-[#5D7D6D] disabled:cursor-not-allowed disabled:opacity-70"
            >
              {loading ? t("common.loading") : t("analyzeScreenshot.submit")}
            </button>
            <button
              type="button"
              className="rounded-2xl border border-stone-300 bg-white px-6 py-4 text-lg font-semibold text-stone-700 transition hover:bg-[#F8F3EB]"
              onClick={() => {
                setFile(null);
                setError("");
                setResult(null);
              }}
            >
              {t("analyzeScreenshot.reset")}
            </button>
          </div>
        </form>
      </SeniorFriendlyFormCard>

      {loading ? (
        <div className="rounded-2xl border border-[#D6E4DA] bg-[#EEF6F0] px-5 py-4 text-lg text-stone-700">{t("result.loading")}</div>
      ) : null}
      {error ? <p className="rounded-2xl border border-[#E8BBB4] bg-[#FFF1EF] px-5 py-4 text-lg text-[#8F453D]">{error}</p> : null}

      {!loading && !error && !result ? (
        <div className="rounded-2xl border border-dashed border-stone-300 bg-[#FAF7F2] px-5 py-5 text-lg text-stone-600">{t("analyzeScreenshot.empty")}</div>
      ) : null}

      {result ? <ResultCard result={result} /> : null}
    </div>
  );
}
