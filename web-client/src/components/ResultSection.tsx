import type { ReactNode } from "react";

interface ResultSectionProps {
  title: string;
  children: ReactNode;
}

export function ResultSection({ title, children }: ResultSectionProps) {
  return (
    <section className="space-y-2">
      <h3 className="text-sm uppercase tracking-[0.2em] text-cyan-100/85">{title}</h3>
      {children}
    </section>
  );
}
