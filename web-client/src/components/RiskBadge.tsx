import type { RiskLevel } from "../types";
import { useI18n } from "../i18n";

const riskStyleMap: Record<RiskLevel, string> = {
  low: "border-emerald-300/45 bg-emerald-400/15 text-emerald-100",
  medium: "border-amber-300/45 bg-amber-400/15 text-amber-100",
  high: "border-rose-300/45 bg-rose-400/20 text-rose-100",
};

export function RiskBadge({ level }: { level: RiskLevel }) {
  const { t } = useI18n();
  const labelMap: Record<RiskLevel, string> = {
    low: t("risk.low"),
    medium: t("risk.medium"),
    high: t("risk.high"),
  };

  return (
    <span
      className={`inline-flex rounded-full border px-3.5 py-1.5 text-xs font-semibold tracking-[0.14em] shadow-[0_10px_30px_-16px_rgba(248,250,252,0.8)] ${riskStyleMap[level]}`}
    >
      {labelMap[level]}
    </span>
  );
}
