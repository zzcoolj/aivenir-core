/**
 :: Language Switcher Component
 :: Supporting the transition of three languages, CEF
 */

"use client";

import { useLocale } from "next-intl";
import { useRouter, usePathname } from "@/i18n/routing";
import { routing } from "@/i18n/routing";

export default function LanguageSwitcher({ compact = false }: { compact?: boolean }) {
  const locale = useLocale();
  const router = useRouter();
  const pathname = usePathname();

  const languages = {
    "zh-CN": { name: "中文", flag: "🇨🇳" },
    "en-US": { name: "English", flag: "🇺🇸" },
    "fr-FR": { name: "Français", flag: "🇫🇷" },
  };

  const handleChange = (newLocale: string) => {
    router.replace(pathname, { locale: newLocale });
  };

  return (
    <div className={compact ? "language-switcher language-switcher--compact" : "language-switcher"}>
      {routing.locales.map((loc) => (
        <button
          key={loc}
          onClick={() => handleChange(loc)}
          className={locale === loc ? "language-switcher__button is-active" : "language-switcher__button"}
          title={languages[loc as keyof typeof languages].name}
        >
          {compact ? loc.slice(0, 2).toUpperCase() : <><span className="mr-1.5">{languages[loc as keyof typeof languages].flag}</span>{languages[loc as keyof typeof languages].name}</>}
        </button>
      ))}
    </div>
  );
}
