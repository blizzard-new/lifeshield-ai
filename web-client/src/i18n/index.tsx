import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import { en } from "./en";
import { zhTW } from "./zh-TW";

export const translations = {
  "zh-TW": zhTW,
  en,
} as const;

export type Locale = keyof typeof translations;
export const defaultLocale: Locale = "zh-TW";

let activeLocale: Locale = defaultLocale;

export function getNestedTranslation(source: Record<string, unknown>, path: string): string | undefined {
  const value = path.split(".").reduce<unknown>((acc, part) => {
    if (acc && typeof acc === "object" && part in acc) {
      return (acc as Record<string, unknown>)[part];
    }
    return undefined;
  }, source);

  return typeof value === "string" ? value : undefined;
}

function translate(path: string, locale: Locale): string {
  const dictionary = translations[locale] as unknown as Record<string, unknown>;
  const fallbackDictionary = translations[defaultLocale] as unknown as Record<string, unknown>;
  return getNestedTranslation(dictionary, path) || getNestedTranslation(fallbackDictionary, path) || path;
}

export function setLocale(locale: Locale): void {
  activeLocale = locale;
}

export function t(path: string): string {
  return translate(path, activeLocale);
}

interface I18nContextValue {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  t: (path: string) => string;
}

const I18nContext = createContext<I18nContextValue>({
  locale: defaultLocale,
  setLocale: () => undefined,
  t,
});

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(defaultLocale);

  const value = useMemo<I18nContextValue>(() => {
    const updateLocale = (nextLocale: Locale) => {
      activeLocale = nextLocale;
      setLocaleState(nextLocale);
    };

    return {
      locale,
      setLocale: updateLocale,
      t: (path: string) => translate(path, locale),
    };
  }, [locale]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  return useContext(I18nContext);
}
