import createMiddleware from 'next-intl/middleware';
import { routing } from './i18n/routing';

export default createMiddleware(routing);

export const config = {
  // Matches all paths, except for API routing, static files, etc.
  matcher: ['/', '/(zh-CN|en-US|fr-FR)/:path*']
};
