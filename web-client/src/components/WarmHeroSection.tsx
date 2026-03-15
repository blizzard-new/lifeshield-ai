import { Link } from "react-router-dom";
import { useI18n } from "../i18n";

const actions = [
  { to: "/analyze-text", key: "hero.ctaText", primary: true },
  { to: "/analyze-url", key: "hero.ctaUrl", primary: false },
  { to: "/analyze-image", key: "hero.ctaImage", primary: false },
] as const;

export function WarmHeroSection() {
  const { t } = useI18n();

  const examples = [
    { title: t("hero.examples.0.title"), body: t("hero.examples.0.body") },
    { title: t("hero.examples.1.title"), body: t("hero.examples.1.body") },
    { title: t("hero.examples.2.title"), body: t("hero.examples.2.body") },
  ];

  return (
    <section className="relative overflow-hidden rounded-3xl border border-stone-200 bg-[linear-gradient(135deg,#FFFCF8_0%,#F7EFE4_48%,#EDF3EE_100%)] px-7 py-10 shadow-[0_18px_42px_rgba(90,66,36,0.1)] sm:px-10 sm:py-12">
      <div className="pointer-events-none absolute -right-12 -top-16 h-56 w-56 rounded-full bg-[#D8E9DD]/70 blur-2xl" />
      <div className="pointer-events-none absolute -left-10 bottom-2 h-52 w-52 rounded-full bg-[#E8D9C5]/60 blur-2xl" />

      <div className="relative grid gap-10 lg:grid-cols-[1.08fr_0.92fr] lg:items-center">
        <div className="space-y-6">
          <p className="inline-flex rounded-full bg-[#F0E5D5] px-4 py-2 text-base font-semibold text-stone-700">{t("hero.badge")}</p>
          <h2 className="text-4xl font-bold leading-tight text-stone-800 sm:text-5xl lg:text-6xl">{t("hero.title")}</h2>
          <p className="max-w-2xl text-xl leading-relaxed text-stone-700">{t("hero.subtitle")}</p>

          <div className="flex flex-wrap gap-4">
            {actions.map((action) => (
              <Link
                key={action.key}
                to={action.to}
                className={[
                  "rounded-2xl border px-6 py-4 text-lg font-semibold leading-none transition focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#B9D0C2]",
                  action.primary
                    ? "border-[#6C8A7A] bg-[#6C8A7A] text-white hover:bg-[#5D7D6D]"
                    : "border-stone-300 bg-white/90 text-stone-700 hover:bg-[#F7F2EA]",
                ].join(" ")}
              >
                {t(action.key)}
              </Link>
            ))}
          </div>

          <ul className="grid gap-3 text-lg text-stone-700 sm:grid-cols-3">
            <li className="rounded-2xl bg-white/75 px-4 py-3">{t("hero.support.0")}</li>
            <li className="rounded-2xl bg-white/75 px-4 py-3">{t("hero.support.1")}</li>
            <li className="rounded-2xl bg-white/75 px-4 py-3">{t("hero.support.2")}</li>
          </ul>
        </div>

        <div className="rounded-3xl border border-stone-200 bg-white/80 p-6 shadow-[0_10px_30px_rgba(60,40,20,0.08)] backdrop-blur-sm">
          <h3 className="text-2xl font-bold text-stone-800">{t("hero.examplesTitle")}</h3>
          <div className="mt-5 space-y-4">
            {examples.map((example, index) => (
              <article key={`${example.title}-${index}`} className="rounded-2xl border border-stone-200 bg-[#FAF7F2] p-4">
                <h4 className="text-xl font-semibold text-stone-800">{example.title}</h4>
                <p className="mt-2 text-lg leading-relaxed text-stone-600">{example.body}</p>
              </article>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
