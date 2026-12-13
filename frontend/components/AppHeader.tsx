"use client";

import { useTranslations } from "next-intl";
import { Link, usePathname } from "@/i18n/routing";
import LanguageSwitcher from "@/components/LanguageSwitcher";

interface AppHeaderProps {
  compact?: boolean;
}

export default function AppHeader({ compact = false }: AppHeaderProps) {
  const t = useTranslations("navigation");
  const pathname = usePathname();

  return (
    <header className="app-header">
      <div className="app-shell app-header__inner">
        <Link href="/" className="app-brand" aria-label="Aivenir">
          <span className="app-brand__mark" aria-hidden="true">A</span>
          <span>
            <span className="app-brand__name">Aivenir</span>
            {!compact && <span className="app-brand__tagline">{t("tagline")}</span>}
          </span>
        </Link>

        <nav className="app-nav" aria-label={t("label")}>
          <Link
            href="/"
            className={pathname === "/" ? "app-nav__link is-active" : "app-nav__link"}
          >
            {t("projects")}
          </Link>
          <Link
            href="/settings"
            className={pathname === "/settings" ? "app-nav__link is-active" : "app-nav__link"}
          >
            <span className="app-nav__icon" aria-hidden="true">⌘</span>
            {t("settings")}
          </Link>
        </nav>

        <LanguageSwitcher compact />
      </div>
    </header>
  );
}
