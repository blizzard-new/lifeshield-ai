import { useEffect, useMemo, useState } from "react";
import { useI18n } from "../i18n";

interface SliderItem {
  id: string;
  label: string;
  title: string;
  body: string;
  signal: string;
  footer: string[];
  tone: string;
}

const tones = [
  "from-cyan-400/30 via-blue-500/20 to-slate-900/80",
  "from-indigo-400/30 via-cyan-400/15 to-slate-900/80",
  "from-sky-400/30 via-blue-400/15 to-slate-900/80",
];

export function Slider() {
  const { t } = useI18n();
  const [activeIndex, setActiveIndex] = useState(0);

  const slides = useMemo<SliderItem[]>(
    () => [
      {
        id: "case-1",
        label: t("hero.slider.case1.label"),
        title: t("hero.slider.case1.title"),
        body: t("hero.slider.case1.body"),
        signal: t("hero.slider.case1.signal"),
        footer: [t("hero.slider.case1.footer.0"), t("hero.slider.case1.footer.1"), t("hero.slider.case1.footer.2")],
        tone: tones[0],
      },
      {
        id: "case-2",
        label: t("hero.slider.case2.label"),
        title: t("hero.slider.case2.title"),
        body: t("hero.slider.case2.body"),
        signal: t("hero.slider.case2.signal"),
        footer: [t("hero.slider.case2.footer.0"), t("hero.slider.case2.footer.1")],
        tone: tones[1],
      },
      {
        id: "case-3",
        label: t("hero.slider.case3.label"),
        title: t("hero.slider.case3.title"),
        body: t("hero.slider.case3.body"),
        signal: t("hero.slider.case3.signal"),
        footer: [t("hero.slider.case3.footer.0"), t("hero.slider.case3.footer.1")],
        tone: tones[2],
      },
    ],
    [t]
  );

  function goTo(index: number) {
    const next = (index + slides.length) % slides.length;
    setActiveIndex(next);
  }

  useEffect(() => {
    const timer = window.setInterval(() => {
      setActiveIndex((prev) => (prev + 1) % slides.length);
    }, 5500);

    return () => window.clearInterval(timer);
  }, [slides.length]);

  return (
    <div className="rounded-3xl border border-white/25 bg-white/10 p-4 shadow-[0_30px_80px_-35px_rgba(56,189,248,0.75)] backdrop-blur-xl sm:p-5">
      <div className="relative h-[300px] overflow-hidden rounded-2xl border border-white/15 bg-slate-950/60 sm:h-[332px]">
        {slides.map((slide, index) => {
          const isActive = activeIndex === index;
          return (
            <article
              key={slide.id}
              className={[
                "absolute inset-0 p-4 transition-all duration-700 sm:p-5",
                isActive ? "translate-x-0 opacity-100" : "pointer-events-none translate-x-8 opacity-0",
              ].join(" ")}
              aria-hidden={!isActive}
            >
              <div className={`h-full rounded-xl border border-white/20 bg-gradient-to-br ${slide.tone} p-4 sm:p-5`}>
                <p className="text-[11px] uppercase tracking-[0.18em] text-cyan-100/85">{slide.label}</p>
                <h3 className="mt-2 text-lg font-semibold text-white">{slide.title}</h3>
                <p className="mt-2 text-sm text-slate-200">{slide.body}</p>
                <p className="mt-3 text-xs font-medium text-cyan-100">{slide.signal}</p>
                <div className="mt-3 space-y-2 rounded-lg border border-white/15 bg-slate-950/45 p-3">
                  {slide.footer.map((item, footerIndex) => (
                    <p key={`${slide.id}-${footerIndex}`} className="text-xs text-slate-200">
                      {item}
                    </p>
                  ))}
                </div>
              </div>
            </article>
          );
        })}
      </div>

      <div className="mt-4 flex items-center justify-between">
        <div className="flex items-center gap-2">
          {slides.map((slide, index) => (
            <button
              key={`dot-${slide.id}`}
              type="button"
              onClick={() => goTo(index)}
              className={[
                "h-2.5 rounded-full transition-all",
                activeIndex === index ? "w-7 bg-cyan-200" : "w-2.5 bg-white/45 hover:bg-white/70",
              ].join(" ")}
              aria-label={slide.label}
            />
          ))}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => goTo(activeIndex - 1)}
            className="rounded-full border border-white/30 bg-white/10 px-3 py-1 text-xs text-slate-100 transition hover:bg-white/20"
            aria-label={t("hero.slider.prev")}
          >
            {t("hero.slider.prev")}
          </button>
          <button
            type="button"
            onClick={() => goTo(activeIndex + 1)}
            className="rounded-full border border-white/30 bg-white/10 px-3 py-1 text-xs text-slate-100 transition hover:bg-white/20"
            aria-label={t("hero.slider.next")}
          >
            {t("hero.slider.next")}
          </button>
        </div>
      </div>
    </div>
  );
}
