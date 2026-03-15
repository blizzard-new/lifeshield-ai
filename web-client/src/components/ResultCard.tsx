import type { WebAssistantResponse } from "../types";
import { useI18n } from "../i18n";
import { AdviceCard } from "./AdviceCard";
import { ResultSummaryCard } from "./ResultSummaryCard";
import { RiskLevelBadge } from "./RiskLevelBadge";

export function ResultCard({ result }: { result: WebAssistantResponse }) {
  const { t } = useI18n();
  const safeReplies = (result.safety_coach?.safe_reply_examples || []).slice(0, 4);
  const nextActions = (result.safety_coach?.next_actions || []).slice(0, 4);
  const warningChecklist = (result.warning_checklist || []).slice(0, 5);
  const fallbackChecklist = [t("result.warningDefaults.0"), t("result.warningDefaults.1"), t("result.warningDefaults.2")];
  const checklistToRender = warningChecklist.length ? warningChecklist : fallbackChecklist;

  const riskTypeMap: Record<string, string> = {
    scam: t("risk.type.scam"),
    investment: t("risk.type.investment"),
    job: t("risk.type.job"),
    shopping: t("risk.type.shopping"),
    unknown: t("risk.type.unknown"),
  };
  const riskLevelMap = {
    low: t("risk.low"),
    medium: t("risk.medium"),
    high: t("risk.high"),
  } as const;
  const supportMessageMap = {
    low: t("result.support.low"),
    medium: t("result.support.medium"),
    high: t("result.support.high"),
  } as const;

  const reasonTone = result.risk_level === "high" ? "danger" : result.risk_level === "medium" ? "warning" : "neutral";
  const score = Math.round(result.risk_score * 100);
  const riskType = riskTypeMap[result.risk_type] ?? t("risk.type.unknown");
  const verdict = `${riskLevelMap[result.risk_level]}｜${riskType}`;
  const hasReasons = result.reasons.length > 0;
  const hasSuggestions = result.suggestions.length > 0;
  const hasSignals = result.signals.length > 0;
  const hasCases = result.similar_cases.length > 0;

  return (
    <section className="space-y-6 rounded-3xl border border-stone-200 bg-white/85 p-6 shadow-[0_10px_30px_rgba(60,40,20,0.08)] backdrop-blur-sm sm:p-8">
      <ResultSummaryCard
        title={t("result.summary")}
        summary={result.summary || t("result.noSummary")}
        verdictLabel={t("result.verdict")}
        verdictValue={verdict}
        supportiveMessage={`${supportMessageMap[result.risk_level]} ${t("result.support.family")}`}
      />

      <section className="rounded-3xl border border-stone-200 bg-[#FFFCF8] p-6 sm:p-7">
        <h3 className="text-2xl font-bold text-stone-800">{t("result.riskLevel")}</h3>
        <div className="mt-4 flex flex-wrap items-center gap-4">
          <RiskLevelBadge level={result.risk_level} />
          <p className="rounded-2xl bg-[#EEF4F0] px-4 py-2 text-lg font-semibold text-stone-700">
            {t("result.riskScore")}：{score} / 100
          </p>
        </div>
        <div className="mt-4 grid gap-2 rounded-2xl bg-[#F4EFE7] px-4 py-4 text-lg text-stone-700 sm:grid-cols-2">
          <p>
            <span className="font-semibold text-stone-800">{t("result.riskType")}：</span>
            {riskType}
          </p>
          <p>
            <span className="font-semibold text-stone-800">{t("result.status")}：</span>
            {result.ok ? t("result.analyzed") : t("result.failed")}
          </p>
        </div>
      </section>

      <section className="rounded-3xl border border-stone-200 bg-[#FFFCF8] p-6 sm:p-7">
        <h3 className="text-2xl font-bold text-stone-800">{t("result.reasons")}</h3>
        {hasReasons ? (
          <ul className="mt-4 space-y-3">
            {result.reasons.slice(0, 6).map((reason, index) => (
              <AdviceCard key={`${index}-${reason}`} tone={reasonTone}>
                {reason}
              </AdviceCard>
            ))}
          </ul>
        ) : (
          <p className="mt-4 text-lg text-stone-600">{t("result.noReasons")}</p>
        )}
      </section>

      <section className="rounded-3xl border border-stone-200 bg-[#FFFCF8] p-6 sm:p-7">
        <h3 className="text-2xl font-bold text-stone-800">{t("result.suggestions")}</h3>
        {hasSuggestions ? (
          <ol className="mt-4 space-y-3">
            {result.suggestions.slice(0, 6).map((suggestion, index) => (
              <AdviceCard key={`${index}-${suggestion}`} tone="safe">
                {index + 1}. {suggestion}
              </AdviceCard>
            ))}
          </ol>
        ) : (
          <p className="mt-4 text-lg text-stone-600">{t("result.noSuggestions")}</p>
        )}

        <div className="mt-6 space-y-4 rounded-2xl border border-[#D9E6DD] bg-[#EEF6F0] p-5">
          <h4 className="text-xl font-semibold text-stone-800">{t("result.safetyCoach")}</h4>

          <div>
            <p className="text-lg font-semibold text-stone-700">{t("result.safeReplies")}</p>
            {safeReplies.length ? (
              <ul className="mt-3 space-y-2">
                {safeReplies.map((item, index) => (
                  <AdviceCard key={`safe-reply-${index}`} tone="neutral">
                    {item}
                  </AdviceCard>
                ))}
              </ul>
            ) : (
              <p className="mt-3 text-lg text-stone-600">{t("result.noSafeReplies")}</p>
            )}
          </div>

          <div>
            <p className="text-lg font-semibold text-stone-700">{t("result.nextActions")}</p>
            {nextActions.length ? (
              <ol className="mt-3 space-y-2">
                {nextActions.map((item, index) => (
                  <AdviceCard key={`next-action-${index}`} tone="safe">
                    {index + 1}. {item}
                  </AdviceCard>
                ))}
              </ol>
            ) : (
              <p className="mt-3 text-lg text-stone-600">{t("result.noNextActions")}</p>
            )}
          </div>

          <div>
            <p className="text-lg font-semibold text-stone-700">{t("result.warningChecklist")}</p>
            <ul className="mt-3 space-y-2">
              {checklistToRender.map((item, index) => (
                <AdviceCard key={`warning-${index}`} tone="warning">
                  {item}
                </AdviceCard>
              ))}
            </ul>
          </div>
        </div>
      </section>

      <section className="rounded-3xl border border-stone-200 bg-[#FFFCF8] p-6 sm:p-7">
        <h3 className="text-2xl font-bold text-stone-800">{t("result.signals")}</h3>
        {hasSignals ? (
          <ul className="mt-4 space-y-3">
            {result.signals.map((signal, index) => (
              <li key={`${signal.label}-${index}`} className="rounded-2xl border border-stone-200 bg-[#FAF7F2] px-4 py-3 text-lg text-stone-700">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <p className="font-semibold text-stone-800">{signal.label}</p>
                  <span className="rounded-xl bg-[#DCE7F1] px-3 py-1 text-base font-semibold text-stone-700">
                    {Math.round(signal.score * 100)}%
                  </span>
                </div>
                {signal.evidence ? <p className="mt-2 text-base text-stone-600">{signal.evidence}</p> : null}
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-4 text-lg text-stone-600">{t("result.noSignals")}</p>
        )}
      </section>

      <section className="rounded-3xl border border-stone-200 bg-[#FFFCF8] p-6 sm:p-7">
        <h3 className="text-2xl font-bold text-stone-800">{t("result.similarCases")}</h3>
        {hasCases ? (
          <ul className="mt-4 space-y-3">
            {result.similar_cases.map((item, index) => (
              <li key={`${item.title}-${index}`} className="rounded-2xl border border-stone-200 bg-[#FAF7F2] px-4 py-3 text-stone-700">
                <p className="text-xl font-semibold text-stone-800">{item.title}</p>
                {item.pattern ? (
                  <p className="mt-2 text-base">
                    <span className="font-semibold">{t("result.sourcePattern")}：</span>
                    {item.pattern}
                  </p>
                ) : null}
                <p className="mt-2 text-base leading-relaxed">{item.snippet || "-"}</p>
                {item.advice ? (
                  <p className="mt-2 text-base leading-relaxed">
                    <span className="font-semibold">{t("result.sourceAdvice")}：</span>
                    {item.advice}
                  </p>
                ) : null}
                <p className="mt-2 text-sm text-stone-500">{item.source === "memory" ? t("result.sourceMemory") : t("result.sourceRetrieval")}</p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-4 text-lg text-stone-600">{t("result.noSimilarCases")}</p>
        )}
      </section>
    </section>
  );
}
