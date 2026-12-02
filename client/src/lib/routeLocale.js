/* Public pages that exist at a language-specific URL.
 *
 * The app's language is otherwise a preference (Settings, ayura_lang), and one URL
 * serves every language, which a search engine indexes only once, in English. The
 * public SEO pages that German searches land on ("ayurveda typ test kostenlos")
 * also exist under /de/, prerendered in German, with hreflang between the copies.
 * main.jsx switches to German before rendering a /de/ URL, so the snapshot hydrates.
 */
import { useLocation } from 'react-router-dom'

const SITE = 'https://ayuraai.in'

// Paths with a German copy at /de<path>. Keep in step with App.jsx, nginx.conf,
// sitemap.xml and scripts/prerender.mjs; server/tests/test_localised_pages.py checks.
export const LOCALISED_PATHS = ['/dosha-test', '/vata', '/pitta', '/kapha']
export const ROUTE_LANGS = ['de']

export function routeLangOf(pathname) {
  const m = /^\/([a-z]{2})(\/|$)/.exec(pathname)
  return m && ROUTE_LANGS.includes(m[1]) ? m[1] : null
}

export function useRouteLocale() {
  const { pathname } = useLocation()
  const lang = routeLangOf(pathname)
  return { lang: lang || 'en', prefix: lang ? `/${lang}` : '' }
}

/* schema.org inLanguage for a page in `lang`. */
export const schemaLang = (lang) => ({ de: 'de' }[lang] || 'en-IN')

/* hreflang set for a localised path, identical on every copy. */
export function alternateLinks(path) {
  return [
    { hrefLang: 'en', href: `${SITE}${path}` },
    ...ROUTE_LANGS.map((l) => ({ hrefLang: l, href: `${SITE}/${l}${path}` })),
    { hrefLang: 'x-default', href: `${SITE}${path}` },
  ]
}
