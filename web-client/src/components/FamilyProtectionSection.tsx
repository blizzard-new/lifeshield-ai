interface FamilyProtectionSectionProps {
  title: string;
  body: string;
  points: string[];
}

export function FamilyProtectionSection({ title, body, points }: FamilyProtectionSectionProps) {
  return (
    <section className="rounded-3xl border border-[#D6E4DA] bg-[linear-gradient(160deg,#F8FCF9_0%,#EDF4EF_100%)] p-8 shadow-[0_10px_30px_rgba(60,40,20,0.08)] sm:p-10">
      <div className="grid gap-8 lg:grid-cols-[1.1fr_0.9fr]">
        <div>
          <h3 className="text-3xl font-bold text-stone-800">{title}</h3>
          <p className="mt-4 text-xl leading-relaxed text-stone-700">{body}</p>
        </div>
        <ul className="space-y-3">
          {points.map((point, index) => (
            <li key={`${point}-${index}`} className="rounded-2xl border border-[#D0DFD4] bg-white/80 px-5 py-4 text-lg text-stone-700">
              {point}
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
