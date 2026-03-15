import { NavLink } from "react-router-dom";
import { useI18n } from "../i18n";

const navItems = [
  { to: "/", labelKey: "nav.home" },
  { to: "/analyze-text", labelKey: "nav.analyzeText" },
  { to: "/analyze-url", labelKey: "nav.analyzeUrl" },
  { to: "/analyze-image", labelKey: "nav.analyzeScreenshot" },
  { to: "/result", labelKey: "nav.resultView" },
];

export function NavBar() {
  const { t } = useI18n();

  return (
    <header className="sticky top-4 z-50 mb-8 rounded-3xl border border-white/15 bg-slate-900/40 px-4 py-4 shadow-[0_20px_80px_rgba(0,0,0,0.35)] backdrop-blur-xl sm:px-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex items-center gap-3">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-cyan-100/30 bg-cyan-300/15 text-sm font-semibold text-cyan-100">
            LS
          </span>
          <div>
            <p className="text-xs tracking-[0.2em] text-cyan-100/75">{t("app.brandTagline")}</p>
            <h1 className="text-lg font-semibold text-white sm:text-xl">{t("app.brandTitle")}</h1>
          </div>
        </div>

        <nav className="flex flex-wrap gap-2">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                [
                  "rounded-full border px-3.5 py-2 text-sm transition",
                  isActive
                    ? "border-cyan-100/60 bg-cyan-100 text-slate-950 shadow-[0_8px_24px_-12px_rgba(207,250,254,0.8)]"
                    : "border-white/20 bg-white/5 text-slate-200 hover:border-cyan-100/45 hover:bg-white/15 hover:text-white",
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
