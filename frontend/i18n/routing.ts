import { defineRouting } from 'next-intl/routing';
import { createNavigation } from 'next-intl/navigation';

export const routing = defineRouting({
  // Supported locales
  locales: ['zh-CN', 'en-US', 'fr-FR'],

  // Default locale
  defaultLocale: 'en-US'
});

// Typed navigation helpers
export const { Link, redirect, usePathname, useRouter } =
  createNavigation(routing);
