import { NavLink } from "react-router-dom";
import { useI18n } from "../i18n";

const navItems = [
  { to: "/", labelKey: "nav.home" },
  { to: "/analyze-text", labelKey: "nav.analyzeText" },
  { to: "/analyze-url", labelKey: "nav.analyzeUrl" },
  { to: "/analyze-image", labelKey: "nav.analyzeScreenshot" },
  { to: "/voice-assist", labelKey: "nav.voiceAssist" },
  { to: "/result", labelKey: "nav.resultView" },
];

export function SeniorFriendlyNavBar() {
  const { t } = useI18n();

  return (
    <header className="sticky top-3 z-50 mb-8 rounded-3xl border border-stone-200/90 bg-[#FFFDF9]/90 px-5 py-5 shadow-[0_14px_38px_rgba(80,60,35,0.08)] backdrop-blur">
      <div className="flex flex-col gap-5">
        <div className="flex items-center gap-4">
          <span className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-[#8CB19E] to-[#6F8CA8] text-lg font-bold text-white">
            LS
          </span>
          <div className="space-y-1">
            <p className="text-sm font-semibold tracking-[0.08em] text-stone-600">{t("app.brandTagline")}</p>
            <h1 className="text-2xl font-bold leading-tight text-stone-800">{t("app.brandTitle")}</h1>
          </div>
        </div>

        <nav className="flex flex-wrap gap-3" aria-label={t("nav.label")}>
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                [
                  "rounded-2xl border px-5 py-3 text-base font-semibold leading-none transition sm:text-lg",
                  isActive
                    ? "border-[#6F8CA8] bg-[#DCE7F1] text-stone-800 shadow-[0_8px_24px_rgba(111,140,168,0.25)]"
                    : "border-stone-200 bg-white text-stone-700 hover:border-stone-300 hover:bg-[#F8F4ED]",
                ].join(" ")
              }
            >
              {t(item.labelKey)}
            </NavLink>
          ))}
        </nav>
      </div>
    </header>
  );
}
