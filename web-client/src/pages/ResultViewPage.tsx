import { Link } from "react-router-dom";
import { ResultCard } from "../components/ResultCard";
import { SeniorFriendlyFormCard } from "../components/SeniorFriendlyFormCard";
import { useI18n } from "../i18n";
import { loadResult } from "../lib/resultStore";

export function ResultViewPage() {
  const { t } = useI18n();
  const latestResult = loadResult();

  return (
    <div className="space-y-7">
      <SeniorFriendlyFormCard title={t("result.title")} description={t("result.description")}>
        <p className="text-lg text-stone-600">{t("result.helper")}</p>
      </SeniorFriendlyFormCard>

      {latestResult ? (
        <ResultCard result={latestResult} />
      ) : (
        <div className="rounded-3xl border border-dashed border-stone-300 bg-[#FAF7F2] p-7">
          <p className="text-xl leading-relaxed text-stone-700">{t("result.empty")}</p>
          <div className="mt-5 flex flex-wrap gap-4">
            <Link
              to="/analyze-text"
              className="rounded-2xl border border-stone-300 bg-white px-6 py-4 text-lg font-semibold text-stone-700 transition hover:bg-[#F8F3EB]"
            >
              {t("nav.analyzeText")}
            </Link>
            <Link
              to="/analyze-url"
              className="rounded-2xl border border-stone-300 bg-white px-6 py-4 text-lg font-semibold text-stone-700 transition hover:bg-[#F8F3EB]"
            >
              {t("nav.analyzeUrl")}
            </Link>
            <Link
              to="/analyze-image"
              className="rounded-2xl border border-stone-300 bg-white px-6 py-4 text-lg font-semibold text-stone-700 transition hover:bg-[#F8F3EB]"
            >
              {t("nav.analyzeScreenshot")}
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
