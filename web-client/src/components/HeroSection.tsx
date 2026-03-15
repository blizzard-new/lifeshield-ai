import { Link } from "react-router-dom";
import { useI18n } from "../i18n";
import { Slider } from "./Slider";
import { StatCard } from "./StatCard";

export function HeroSection() {
  const { t } = useI18n();

  const stats = [
    {
      label: t("hero.stats.analysisModes.label"),
      value: t("hero.stats.analysisModes.value"),
    },
    {
      label: t("hero.stats.outputChannels.label"),
      value: t("hero.stats.outputChannels.value"),
    },
    {
      label: t("hero.stats.workflow.label"),
      value: t("hero.stats.workflow.value"),
    },
  ];

  return (
    <section className="rounded-3xl border border-white/10 bg-slate-800/40 p-5 shadow-[0_20px_80px_rgba(0,0,0,0.35)] backdrop-blur-xl sm:p-7">
      <div className="grid gap-7 lg:grid-cols-[1.05fr_0.95fr] lg:items-center">
        <div>
          <p className="inline-flex rounded-full border border-cyan-200/30 bg-cyan-100/10 px-3 py-1 text-xs tracking-[0.2em] text-cyan-100/80">
            {t("hero.badge")}
          </p>
          <h1 className="mt-4 text-3xl font-semibold leading-tight text-white sm:text-4xl lg:text-5xl">{t("hero.title")}</h1>
          <p className="mt-4 max-w-2xl text-base leading-relaxed text-slate-200 sm:text-lg">{t("hero.subtitle")}</p>

          <div className="mt-6 flex flex-wrap items-center gap-3">
            <Link
              to="/analyze-text"
              className="rounded-full border border-cyan-100/50 bg-cyan-200 px-6 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-white"
            >
              {t("hero.ctaText")}
            </Link>
            <Link
              to="/analyze-image"
              className="rounded-full border border-white/25 bg-white/10 px-6 py-2.5 text-sm font-semibold text-slate-100 transition hover:bg-white/20"
            >
              {t("hero.ctaImage")}
            </Link>
            <Link
              to="/result"
              className="rounded-full border border-white/20 px-5 py-2.5 text-sm text-slate-200 transition hover:border-cyan-200/40 hover:text-white"
            >
              {t("hero.ctaResult")}
            </Link>
          </div>

          <dl className="mt-7 grid gap-3 sm:grid-cols-3">
            {stats.map((item) => (
              <StatCard key={item.label} label={item.label} value={item.value} />
            ))}
          </dl>
        </div>

        <Slider />
      </div>
    </section>
  );
}
