import { type ReactNode } from "react";
import { useI18n } from "../i18n";
import { GlassPanel } from "./GlassPanel";

interface PageShellProps {
  title: string;
  description: string;
  children: ReactNode;
}

export function PageShell({ title, description, children }: PageShellProps) {
  const { t } = useI18n();

  return (
    <section className="space-y-5">
      <GlassPanel as="header" className="px-5 py-5 sm:px-6">
        <p className="text-xs tracking-[0.2em] text-cyan-100/75">{t("common.analysisWorkspace")}</p>
        <h2 className="mt-2 text-2xl font-semibold text-white sm:text-3xl">{title}</h2>
        <p className="mt-2 text-sm text-slate-200">{description}</p>
      </GlassPanel>
      {children}
    </section>
  );
}
