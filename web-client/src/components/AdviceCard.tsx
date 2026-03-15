import type { ReactNode } from "react";

interface AdviceCardProps {
  children: ReactNode;
  tone?: "neutral" | "warning" | "danger" | "safe";
}

const toneMap: Record<NonNullable<AdviceCardProps["tone"]>, string> = {
  neutral: "border-stone-200 bg-[#FAF7F2] text-stone-700",
  warning: "border-[#E5C8A2] bg-[#FFF6EA] text-stone-700",
  danger: "border-[#E5B5AF] bg-[#FFF0EF] text-stone-700",
  safe: "border-[#CFE0D4] bg-[#EEF6F0] text-stone-700",
};

export function AdviceCard({ children, tone = "neutral" }: AdviceCardProps) {
  return <li className={`rounded-2xl border px-4 py-3 text-lg leading-relaxed ${toneMap[tone]}`}>{children}</li>;
}
