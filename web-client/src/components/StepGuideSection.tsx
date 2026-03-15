interface StepGuideSectionProps {
  title: string;
  steps: string[];
}

export function StepGuideSection({ title, steps }: StepGuideSectionProps) {
  return (
    <section className="rounded-3xl border border-stone-200 bg-white/80 p-8 shadow-[0_10px_30px_rgba(60,40,20,0.08)] backdrop-blur-sm sm:p-10">
      <h3 className="text-3xl font-bold text-stone-800">{title}</h3>
      <ol className="mt-6 space-y-4">
        {steps.map((step, index) => (
          <li key={`${step}-${index}`} className="flex gap-4 rounded-2xl bg-[#FAF7F2] px-5 py-4 text-lg leading-relaxed text-stone-700">
            <span className="mt-0.5 inline-flex h-8 w-8 flex-none items-center justify-center rounded-full bg-[#DCE7F1] text-base font-semibold text-stone-700">
              {index + 1}
            </span>
            <span>{step}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
