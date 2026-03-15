import { useI18n } from "../i18n";

export function SuggestionList({ suggestions }: { suggestions: string[] }) {
  const { t } = useI18n();

  if (!suggestions.length) {
    return <p className="text-sm text-slate-300">{t("result.noSuggestions")}</p>;
  }

  return (
    <ol className="space-y-2 text-sm text-slate-100">
      {suggestions.map((suggestion, index) => (
        <li key={`${index}-${suggestion}`} className="rounded-2xl border border-white/15 bg-slate-950/40 p-3">
          <span className="mr-2 text-cyan-100">{index + 1}.</span>
          {suggestion}
        </li>
      ))}
    </ol>
  );
}
