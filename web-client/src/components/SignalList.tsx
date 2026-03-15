import type { NormalizedSignal } from "../types";
import { useI18n } from "../i18n";

export function SignalList({ signals }: { signals: NormalizedSignal[] }) {
  const { t } = useI18n();

  if (!signals.length) {
    return <p className="text-sm text-slate-300">{t("result.noSignals")}</p>;
  }

  return (
    <ul className="space-y-2">
      {signals.map((signal, index) => (
        <li key={`${signal.label}-${index}`} className="rounded-2xl border border-white/15 bg-slate-950/40 p-3">
          <div className="flex items-center justify-between gap-2">
            <p className="text-sm font-medium text-slate-100">{signal.label}</p>
            <span className="rounded-full border border-cyan-100/35 bg-cyan-200/10 px-2 py-0.5 text-xs text-cyan-100">
              {Math.round(signal.score * 100)}%
            </span>
          </div>
          {signal.evidence ? <p className="mt-1 text-xs text-slate-300">{signal.evidence}</p> : null}
        </li>
      ))}
    </ul>
  );
}
