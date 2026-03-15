import { Link } from "react-router-dom";
import { ElderActionCard } from "../components/ElderActionCard";
import { FamilyProtectionSection } from "../components/FamilyProtectionSection";
import { StepGuideSection } from "../components/StepGuideSection";
import { WarmHeroSection } from "../components/WarmHeroSection";
import { useI18n } from "../i18n";

export function HomePage() {
  const { t } = useI18n();

  const actionCards = [
    {
      to: "/analyze-text",
      title: t("home.actionCards.text.title"),
      description: t("home.actionCards.text.description"),
      cta: t("home.actionCards.text.cta"),
    },
    {
      to: "/analyze-url",
      title: t("home.actionCards.url.title"),
      description: t("home.actionCards.url.description"),
      cta: t("home.actionCards.url.cta"),
    },
    {
      to: "/analyze-image",
      title: t("home.actionCards.image.title"),
      description: t("home.actionCards.image.description"),
      cta: t("home.actionCards.image.cta"),
    },
    {
      to: "/voice-assist",
      title: t("home.actionCards.voice.title"),
      description: t("home.actionCards.voice.description"),
      cta: t("home.actionCards.voice.cta"),
    },
  ];

  const steps = [t("home.how.steps.0"), t("home.how.steps.1"), t("home.how.steps.2"), t("home.how.steps.3")];
  const familyPoints = [t("home.family.points.0"), t("home.family.points.1"), t("home.family.points.2")];

  return (
    <div className="space-y-10">
      <WarmHeroSection />

      <section className="space-y-5">
        <div className="space-y-2 px-1">
          <p className="text-lg font-semibold text-stone-600">{t("home.actionsLabel")}</p>
          <h2 className="text-3xl font-bold text-stone-800 sm:text-4xl">{t("home.actionsTitle")}</h2>
        </div>
        <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-4">
          {actionCards.map((item) => (
            <ElderActionCard
              key={item.to}
              to={item.to}
              title={item.title}
              description={item.description}
              cta={item.cta}
            />
          ))}
        </div>
      </section>

      <StepGuideSection title={t("home.how.title")} steps={steps} />

      <FamilyProtectionSection title={t("home.family.title")} body={t("home.family.body")} points={familyPoints} />

      <section className="rounded-3xl border border-stone-200 bg-white/85 p-8 shadow-[0_10px_30px_rgba(60,40,20,0.08)] sm:p-10">
        <h3 className="text-3xl font-bold text-stone-800">{t("home.reassurance.title")}</h3>
        <p className="mt-4 text-xl leading-relaxed text-stone-700">{t("home.reassurance.body")}</p>
        <ul className="mt-6 grid gap-4 md:grid-cols-3">
          <li className="rounded-2xl bg-[#F5EFE6] px-5 py-4 text-xl font-semibold text-stone-700">{t("home.reassurance.items.0")}</li>
          <li className="rounded-2xl bg-[#F5EFE6] px-5 py-4 text-xl font-semibold text-stone-700">{t("home.reassurance.items.1")}</li>
          <li className="rounded-2xl bg-[#F5EFE6] px-5 py-4 text-xl font-semibold text-stone-700">{t("home.reassurance.items.2")}</li>
        </ul>
        <Link
          to="/result"
          className="mt-7 inline-flex rounded-2xl border border-stone-300 bg-white px-6 py-4 text-lg font-semibold text-stone-700 transition hover:bg-[#F8F3EB]"
        >
          {t("home.reassurance.cta")}
        </Link>
      </section>
    </div>
  );
}
