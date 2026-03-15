import type { RiskLevel } from "../types";
import { useI18n } from "../i18n";

const styleMap: Record<RiskLevel, string> = {
  low: "border-[#A9C6B4] bg-[#EAF4EE] text-[#3F5F4E]",
  medium: "border-[#E5C8A2] bg-[#FFF4E7] text-[#8A5E2C]",
  high: "border-[#E7B6B0] bg-[#FEEEEE] text-[#9A4A42]",
};

export function RiskLevelBadge({ level }: { level: RiskLevel }) {
  const { t } = useI18n();

  const labelMap: Record<RiskLevel, string> = {
    low: t("risk.low"),
    medium: t("risk.medium"),
    high: t("risk.high"),
  };

  return <span className={`inline-flex rounded-2xl border px-4 py-2 text-lg font-semibold ${styleMap[level]}`}>{labelMap[level]}</span>;
}
