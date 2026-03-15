import type { SimilarCase } from "../types";
import { useI18n } from "../i18n";

export function SimilarCaseList({ cases }: { cases: SimilarCase[] }) {
  const { t } = useI18n();

  if (!cases.length) {
    return <p className="text-sm text-slate-300">{t("result.noSimilarCases")}</p>;
  }

  return (
    <ul className="space-y-2">
      {cases.map((item, index) => (
        <li key={`${item.title}-${index}`} className="rounded-2xl border border-white/15 bg-slate-950/40 p-3">
          <p className="text-sm font-semibold text-slate-100">{item.title}</p>
          {item.pattern ? (
            <p className="mt-1 text-xs text-slate-300">
              {t("result.sourcePattern")}: {item.pattern}
            </p>
          ) : null}
          <p className="mt-1 text-xs text-slate-300">{item.snippet || "-"}</p>
          {item.advice ? (
            <p className="mt-1 text-xs text-slate-300">
              {t("result.sourceAdvice")}: {item.advice}
            </p>
          ) : null}
          <p className="mt-2 text-[11px] tracking-[0.14em] text-cyan-100/70">
            {item.source === "memory" ? t("result.sourceMemory") : t("result.sourceRetrieval")}
          </p>
        </li>
      ))}
    </ul>
  );
}
