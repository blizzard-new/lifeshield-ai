import type { ReactNode } from "react";

interface SeniorFriendlyFormCardProps {
  title: string;
  description: string;
  helperText?: string;
  children: ReactNode;
}

export function SeniorFriendlyFormCard({ title, description, helperText, children }: SeniorFriendlyFormCardProps) {
  return (
    <section className="rounded-3xl border border-stone-200 bg-white/85 p-8 shadow-[0_10px_30px_rgba(60,40,20,0.08)] backdrop-blur-sm sm:p-10">
      <h2 className="text-4xl font-bold leading-tight text-stone-800 sm:text-5xl">{title}</h2>
      <p className="mt-4 text-xl leading-relaxed text-stone-700">{description}</p>
      {helperText ? <p className="mt-3 rounded-2xl bg-[#F4EFE7] px-4 py-3 text-lg text-stone-600">{helperText}</p> : null}
      <div className="mt-7">{children}</div>
    </section>
  );
}
