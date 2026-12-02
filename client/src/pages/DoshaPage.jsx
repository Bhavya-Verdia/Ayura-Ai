/* /vata, /pitta and /kapha: one page per dosha.
 *
 * Search asks "what is vata dosha", "pitta diet", "kapha symptoms"; until these
 * pages existed the site had one paragraph per dosha, on /dosha-test. The text is
 * authored in doshaPages/content.js and the food lists are generated from the diet
 * library (doshaPages/foods.generated.js), so a page cannot recommend a food the
 * plan engine marks as aggravating. German copies live under /de/ (see lib/routeLocale). */
import { Link } from 'react-router-dom'
import { Helmet } from 'react-helmet-async'
import { Trans } from 'react-i18next'
import { useAuth } from '../providers/AuthContext'
import { DOSHA_CONTENT } from './doshaPages/content'
import { FOODS } from './doshaPages/foods.generated'
import { useRouteLocale, alternateLinks, schemaLang } from '../lib/routeLocale'
import { tr } from '../lib/tr'
import './Landing.css'
import './DoshaTest.css'
import './DoshaPage.css'

const SITE = 'https://ayuraai.in'
const ORDER = ['vata', 'pitta', 'kapha']

const categoryLabel = (c) => ({
  grain: tr('ui.doshaPage.cat.grain', 'Grains'),
  legume: tr('ui.doshaPage.cat.legume', 'Pulses'),
  vegetable: tr('ui.doshaPage.cat.vegetable', 'Vegetables'),
  fruit: tr('ui.doshaPage.cat.fruit', 'Fruit'),
  dairy: tr('ui.doshaPage.cat.dairy', 'Dairy'),
  vegan_protein: tr('ui.doshaPage.cat.vegan_protein', 'Soy and plant protein'),
  nut_seed: tr('ui.doshaPage.cat.nut_seed', 'Nuts and seeds'),
  oil: tr('ui.doshaPage.cat.oil', 'Oils and fats'),
  spice: tr('ui.doshaPage.cat.spice', 'Spices'),
  beverage: tr('ui.doshaPage.cat.beverage', 'Drinks'),
}[c] || c)

function FoodList({ foods }) {
  const groups = []
  for (const f of foods) {
    const last = groups[groups.length - 1]
    if (last && last.category === f.category) last.items.push(f)
    else groups.push({ category: f.category, items: [f] })
  }
  return (
    <dl className="dp-foods">
      {groups.map((g) => (
        <div key={g.category} className="dp-food-group">
          <dt>{categoryLabel(g.category)}</dt>
          <dd>{g.items.map((f) => f.name).join(' · ')}</dd>
        </div>
      ))}
    </dl>
  )
}

export default function DoshaPage({ dosha }) {
  const { user } = useAuth()
  const { prefix, lang } = useRouteLocale()
  const c = DOSHA_CONTENT[dosha]
  const foods = FOODS[dosha]
  const path = `/${dosha}`
  const url = `${SITE}${prefix}${path}`
  const others = ORDER.filter((d) => d !== dosha)
  const testHref = `${prefix}/dosha-test#take-the-test`

  const jsonLd = {
    '@context': 'https://schema.org',
    '@graph': [
      {
        '@type': 'Article',
        '@id': `${url}#article`,
        headline: c.title,
        description: c.metaDesc,
        url,
        inLanguage: schemaLang(lang),
        about: { '@type': 'Thing', name: `${c.name} dosha` },
        author: { '@id': `${SITE}/#organization` },
        publisher: { '@id': `${SITE}/#organization` },
        isPartOf: { '@id': `${SITE}/#website` },
      },
      {
        '@type': 'BreadcrumbList',
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Ayura AI', item: SITE },
          { '@type': 'ListItem', position: 2, name: tr('ui.doshaPage.crumbTest', 'Dosha test'), item: `${SITE}${prefix}/dosha-test` },
          { '@type': 'ListItem', position: 3, name: c.name, item: url },
        ],
      },
      {
        '@type': 'FAQPage',
        '@id': `${url}#faq`,
        mainEntity: c.faq.map(([q, a]) => ({ '@type': 'Question', name: q, acceptedAnswer: { '@type': 'Answer', text: a } })),
      },
    ],
  }

  return (
    <div className="landing-root">
      <Helmet>
        <html lang={lang} />
        <title>{`${c.title} | Ayura AI`}</title>
        <meta name="description" content={c.metaDesc} />
        <link rel="canonical" href={url} />
        {alternateLinks(path).map((l) => <link key={l.hrefLang} rel="alternate" hrefLang={l.hrefLang} href={l.href} />)}
        <meta property="og:title" content={`${c.title} | Ayura AI`} />
        <meta property="og:description" content={c.metaDesc} />
        <meta property="og:url" content={url} />
        <meta name="twitter:title" content={`${c.title} | Ayura AI`} />
        <meta name="twitter:description" content={c.metaDesc} />
        <script type="application/ld+json">{JSON.stringify(jsonLd)}</script>
      </Helmet>

      <header className="lnd-nav-wrap scrolled">
        <nav className="lnd-nav">
          <Link to="/" className="lnd-brand">
            <div className="lnd-brand-mark-wrap">
              <img src="/favicon.svg" alt={tr('ui.doshaTest.ayuraAiLogo', 'Ayura AI Logo')} className="lnd-brand-mark" />
            </div>
            <span className="lnd-brand-text"><Trans i18nKey="ui.doshaTest.ayura0Ai0" defaults={"Ayura <0>AI</0>"} components={[<span style={{ color: 'var(--ayura-teal)', fontWeight: 800 }} />]} /></span>
          </Link>
          <div className="lnd-nav-actions">
            {user
              ? <Link to="/dashboard" className="lnd-nav-link">{tr('ui.doshaTest.dashboard', 'Dashboard')}</Link>
              : <Link to="/login" className="lnd-nav-link">{tr('ui.doshaTest.signIn', 'Sign In')}</Link>}
            <Link to={testHref} className="lnd-cta-pill">{tr('ui.doshaPage.navTest', 'Free dosha test')}</Link>
          </div>
        </nav>
      </header>

      <article className="dp-root" style={{ '--dosha': c.color }}>
        <header className="dt-hero dp-hero">
          <span className="lnd-section-kicker">{c.tagline}</span>
          <h1 className="dt-hero-title">{c.h1} <span className="dp-sanskrit">{c.sanskrit}</span></h1>
          <p className="dt-hero-sub">{c.intro}</p>
          <div className="dt-hero-actions">
            <Link to={testHref} className="lnd-cta-main">{tr('ui.doshaPage.heroCta', 'Find your dosha: free test →')}</Link>
          </div>
        </header>

        <section className="dp-section">
          <h2>{tr('ui.doshaPage.hQualities', 'Qualities and seat')}</h2>
          <p>{c.qualitiesNote}</p>
          <ul className="dp-chips">
            {c.qualities.map(([s, e]) => <li key={s}><strong>{s}</strong> · {e}</li>)}
          </ul>
          <p>{c.seat}</p>
          <h3>{tr('ui.doshaPage.hSubtypes', 'The five subtypes of {{name}}', { name: c.name })}</h3>
          <ul className="dp-list">
            {c.subtypes.map(([s, e]) => <li key={s}><strong>{s}</strong>: {e}</li>)}
          </ul>
        </section>

        <section className="dp-section dp-two">
          <div>
            <h2>{tr('ui.doshaPage.hBody', 'The {{name}} body type', { name: c.name })}</h2>
            <ul className="dp-list">{c.bodyType.map((x) => <li key={x}>{x}</li>)}</ul>
          </div>
          <div>
            <h2>{tr('ui.doshaPage.hSigns', 'Signs of {{name}} imbalance', { name: c.name })}</h2>
            <ul className="dp-list">{c.signs.map((x) => <li key={x}>{x}</li>)}</ul>
          </div>
        </section>

        <section className="dp-section">
          <h2>{tr('ui.doshaPage.hCauses', 'What aggravates {{name}}', { name: c.name })}</h2>
          <ul className="dp-list dp-cols">{c.causes.map((x) => <li key={x}>{x}</li>)}</ul>
        </section>

        <section className="dp-section">
          <h2>{tr('ui.doshaPage.hDiet', 'Diet for {{name}}', { name: c.name })}</h2>
          <p>{c.dietPrinciple}</p>
          <h3>{tr('ui.doshaPage.hFavour', 'Foods that settle {{name}}', { name: c.name })}</h3>
          <FoodList foods={foods.favour} />
          <h3>{tr('ui.doshaPage.hReduce', 'Foods that aggravate {{name}}', { name: c.name })}</h3>
          <FoodList foods={foods.reduce} />
          <p className="dp-note">
            {tr('ui.doshaPage.foodNote', 'From the Ayura AI food library, which marks each food\'s effect on the three doshas from its classical qualities. This is general guidance: a health condition, a medicine, an allergy or pregnancy can change what is right for you, and your plan in Ayura AI checks each food against them.')}
          </p>
        </section>

        <section className="dp-section dp-two">
          <div>
            <h2>{tr('ui.doshaPage.hRoutine', 'Daily routine')}</h2>
            <ul className="dp-list">{c.routine.map((x) => <li key={x}>{x}</li>)}</ul>
          </div>
          <div>
            <h2>{tr('ui.doshaPage.hExercise', 'Yoga and exercise')}</h2>
            <p>{c.exercise}</p>
            <h2>{tr('ui.doshaPage.hSeason', 'Seasons and time of day')}</h2>
            <p>{c.season}</p>
          </div>
        </section>

        <section className="dp-section" id="faq">
          <h2>{tr('ui.doshaPage.hFaq', '{{name}} questions', { name: c.name })}</h2>
          <div className="lnd-faq-list">
            {c.faq.map(([q, a]) => (
              <details key={q} className="lnd-faq-item">
                <summary className="lnd-faq-q"><span>{q}</span><span className="lnd-faq-icon" aria-hidden="true">+</span></summary>
                <p className="lnd-faq-a">{a}</p>
              </details>
            ))}
          </div>
        </section>

        <section className="lnd-cta-section">
          <div className="lnd-cta-box">
            <h2 className="lnd-cta-box-title">{tr('ui.doshaPage.ctaTitle', 'Are you {{name}}?', { name: c.name })}</h2>
            <p className="lnd-cta-box-desc">
              {tr('ui.doshaPage.ctaDesc', 'Most people are a mix of two doshas. The free test takes about 4 minutes, needs no sign-up, and shows your own Vata, Pitta and Kapha balance.')}
            </p>
            <div className="lnd-cta-box-actions">
              <Link to={testHref} className="lnd-cta-main">{tr('ui.doshaPage.ctaButton', 'Take the free dosha test →')}</Link>
            </div>
            <p className="dp-others">
              {tr('ui.doshaPage.readAlso', 'Read also:')}{' '}
              {others.map((d, i) => (
                <span key={d}>{i > 0 && ' · '}<Link to={`${prefix}/${d}`}>{DOSHA_CONTENT[d].h1}</Link></span>
              ))}
            </p>
          </div>
        </section>
      </article>

      <footer className="dt-footer">
        <div className="dt-footer-inner">
          <Link to="/" className="lnd-brand">
            <img src="/favicon.svg" alt={tr('ui.doshaTest.ayuraAiLogo', 'Ayura AI Logo')} className="lnd-brand-mark" />
            <span className="lnd-brand-text">{tr('ui.doshaTest.ayuraAi', 'Ayura AI')}</span>
          </Link>
          <nav className="dt-footer-links">
            <Link to="/">{tr('ui.doshaTest.home', 'Home')}</Link>
            <Link to={`${prefix}/dosha-test`}>{tr('ui.doshaPage.crumbTest', 'Dosha test')}</Link>
            {ORDER.map((d) => <Link key={d} to={`${prefix}/${d}`}>{DOSHA_CONTENT[d].name}</Link>)}
            <Link to="/about">{tr('ui.doshaPage.about', 'About')}</Link>
            <Link to="/privacy">{tr('ui.doshaTest.privacy', 'Privacy')}</Link>
          </nav>
          <p className="dt-footer-copy">{tr('ui.doshaPage.disclaimer', 'Ayurvedic wellness information, not medical advice. See a doctor for symptoms that persist or worry you.')}</p>
        </div>
      </footer>
    </div>
  )
}
