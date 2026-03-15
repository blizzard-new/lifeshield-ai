interface ResultSummaryCardProps {
  title: string;
  summary: string;
  verdictLabel: string;
  verdictValue: string;
  supportiveMessage: string;
}

export function ResultSummaryCard({ title, summary, verdictLabel, verdictValue, supportiveMessage }: ResultSummaryCardProps) {
  return (
    <section className="rounded-3xl border border-stone-200 bg-[#FFFDF9] p-6 shadow-[0_10px_30px_rgba(60,40,20,0.08)] sm:p-8">
      <h3 className="text-2xl font-bold text-stone-800">{title}</h3>
      <p className="mt-3 text-xl leading-relaxed text-stone-700">{summary}</p>
      <p className="mt-5 rounded-2xl bg-[#EEF4F0] px-4 py-3 text-lg text-stone-700">
        <span className="font-semibold text-stone-800">{verdictLabel}：</span>
        {verdictValue}
      </p>
      <p className="mt-4 rounded-2xl bg-[#F5EFE6] px-4 py-3 text-lg leading-relaxed text-stone-700">{supportiveMessage}</p>
    </section>
  );
}
