import { Link } from 'react-router-dom'
import { Helmet } from 'react-helmet-async'
import { useAuth } from '../providers/AuthContext'
import { Wind, Flame, Mountain, ClipboardList, Sparkles, HeartPulse, Salad, Sun } from 'lucide-react'
import { tr } from '../lib/tr'
import { Trans } from 'react-i18next'
import './Landing.css'
import './DoshaTest.css'
import PublicDoshaQuiz from './doshaTest/PublicDoshaQuiz'
import { useRouteLocale, alternateLinks, schemaLang } from '../lib/routeLocale'

const DOSHAS = [
  {
    name: 'Vata',
    sanskrit: 'वात',
    get elements() { return tr("ui.doshaTest.vata.elements", "Air + Ether") },
    Icon: Wind,
    color: '#e6a23c',
    get summary() { return tr("ui.doshaTest.vata.summary", "The energy of movement — governs breath, circulation, and the nervous system.") },
    get balanced() { return tr("ui.doshaTest.vata.balanced", "Creative, energetic, quick-thinking, adaptable.") },
    get imbalanced() { return tr("ui.doshaTest.vata.imbalanced", "Anxiety, dry skin, bloating, restlessness, irregular sleep.") },
    get traits() { return [tr("ui.doshaTest.vata.trait1", "Light, lean frame"), tr("ui.doshaTest.vata.trait2", "Dry skin & hair"), tr("ui.doshaTest.vata.trait3", "Fast, active mind"), tr("ui.doshaTest.vata.trait4", "Variable appetite")] },
  },
  {
    name: 'Pitta',
    sanskrit: 'पित्त',
    get elements() { return tr("ui.doshaTest.pitta.elements", "Fire + Water") },
    Icon: Flame,
    color: '#f97316',
    get summary() { return tr("ui.doshaTest.pitta.summary", "The energy of transformation — governs digestion, metabolism, and intellect.") },
    get balanced() { return tr("ui.doshaTest.pitta.balanced", "Focused, ambitious, sharp intellect, strong digestion.") },
    get imbalanced() { return tr("ui.doshaTest.pitta.imbalanced", "Irritability, acidity, inflammation, skin rashes, overheating.") },
    get traits() { return [tr("ui.doshaTest.pitta.trait1", "Medium, athletic build"), tr("ui.doshaTest.pitta.trait2", "Warm body, strong appetite"), tr("ui.doshaTest.pitta.trait3", "Sharp, goal-driven mind"), tr("ui.doshaTest.pitta.trait4", "Sound but light sleep")] },
  },
  {
    name: 'Kapha',
    sanskrit: 'कफ',
    get elements() { return tr("ui.doshaTest.kapha.elements", "Earth + Water") },
    Icon: Mountain,
    color: '#5cab74',
    get summary() { return tr("ui.doshaTest.kapha.summary", "The energy of structure — governs immunity, strength, and stability.") },
    get balanced() { return tr("ui.doshaTest.kapha.balanced", "Calm, loving, patient, strong stamina and immunity.") },
    get imbalanced() { return tr("ui.doshaTest.kapha.imbalanced", "Weight gain, sluggishness, congestion, attachment, low motivation.") },
    get traits() { return [tr("ui.doshaTest.kapha.trait1", "Solid, sturdy build"), tr("ui.doshaTest.kapha.trait2", "Smooth, oily skin"), tr("ui.doshaTest.kapha.trait3", "Calm, steady temperament"), tr("ui.doshaTest.kapha.trait4", "Deep, long sleep")] },
  },
]

const STEPS = [
  { Icon: ClipboardList, get title() { return tr("ui.doshaTest.step1Title", "Answer 22 questions here") }, get desc() { return tr("ui.doshaTest.step1Desc", "About your body, digestion, energy, sleep and temperament, drawn from the classical Ashtavidha Pariksha. No sign-up needed.") } },
  { Icon: Sparkles, get title() { return tr("ui.doshaTest.step2Title", "See your Prakriti at once") }, get desc() { return tr("ui.doshaTest.step2Desc", "Your answers are scored across Vata, Pitta and Kapha by a fixed, weighted method — the same one your account uses — and shown with how clear the result is.") } },
  { Icon: HeartPulse, get title() { return tr("ui.doshaTest.step3Title", "Add how you feel now") }, get desc() { return tr("ui.doshaTest.step3Desc", "In a free account, a few questions about current symptoms give your Vikriti, the imbalance you have today. Your test answers carry over.") } },
  { Icon: Salad, get title() { return tr("ui.doshaTest.step4Title", "Get plans built on it") }, get desc() { return tr("ui.doshaTest.step4Desc", "Diet, yoga, daily routine, Panchakarma and herbal remedies, each checked against your health conditions, medicines, allergies and pregnancy.") } },
]

const BENEFITS = [
  { Icon: Salad, get title() { return tr('ui.doshaTest.eatForYourBodyType', 'Eat for your body type') }, get desc() { return tr('ui.doshaTest.knowWhichFoodsBalanceYour', 'Know which foods balance your dosha and which aggravate it — no generic diets.') } },
  { Icon: Sun, get title() { return tr('ui.doshaTest.buildTheRightDailyRoutine', 'Build the right daily routine') }, get desc() { return tr('ui.doshaTest.aDinacharyaDailyRhythmMatched', 'A Dinacharya (daily rhythm) matched to your constitution and the season.') } },
  { Icon: HeartPulse, get title() { return tr('ui.doshaTest.preventImbalanceEarly', 'Prevent imbalance early') }, get desc() { return tr('ui.doshaTest.spotTheSignsOfVata', 'Spot the signs of Vata, Pitta, or Kapha excess before they become problems.') } },
  { Icon: Sparkles, get title() { return tr('ui.doshaTest.trainAndRestSmarter', 'Train and rest smarter') }, get desc() { return tr('ui.doshaTest.yogaPranayamaAndExerciseIntensities', 'Yoga, pranayama, and exercise intensities suited to your energy and tendencies.') } },
]

const FAQS = [
  { get q() { return tr("ui.doshaTest.faqWhatQ", "What is a dosha test?") }, get a() { return tr("ui.doshaTest.faqWhatA", "A dosha test is an Ayurvedic assessment that identifies your Prakriti — your natural mind-body constitution, made up of three doshas: Vata, Pitta, and Kapha. Knowing your dominant dosha lets you tailor diet, exercise, and lifestyle to keep yourself in balance.") } },
  { get q() { return tr("ui.doshaTest.faqFreeQ", "Is the Ayura AI dosha test free? Do I need an email?") }, get a() { return tr("ui.doshaTest.faqFreeA", "Yes, it is free, and you do not need an account or an email address to take it or to see your result. Your answers stay in your browser. If you then want plans built on your result, a free account carries your answers over so you do not answer again.") } },
  { get q() { return tr("ui.doshaTest.faqDoshasQ", "What are Vata, Pitta, and Kapha?") }, get a() { return tr("ui.doshaTest.faqDoshasA", "They are the three doshas — the biological energies that govern every function in the body. Vata (Air + Ether) controls movement, Pitta (Fire + Water) controls metabolism and digestion, and Kapha (Earth + Water) controls structure and immunity. Everyone has all three, in a unique ratio.") } },
  { get q() { return tr("ui.doshaTest.faqAccurateQ", "How accurate is the Ayura AI dosha test?") }, get a() { return tr("ui.doshaTest.faqAccurateA", "The test uses a deterministic scoring system based on the classical Ashtavidha Pariksha (eightfold examination) rather than a generic personality quiz, and it reports how clear your result is. It is a self-report questionnaire, so treat it as a starting point: an examination by an Ayurvedic practitioner remains the reference.") } },
  { get q() { return tr("ui.doshaTest.faqLongQ", "How long does the dosha test take?") }, get a() { return tr("ui.doshaTest.faqLongA", "About four minutes. There are 22 questions about your physical traits, digestion, energy, sleep, and temperament.") } },
  { get q() { return tr("ui.doshaTest.faqChangeQ", "Can my dosha change over time?") }, get a() { return tr("ui.doshaTest.faqChangeA", "Your Prakriti (birth constitution) stays the same for life, but your current state — called Vikriti — shifts with diet, season, stress, and age. Ayura AI tracks both so your plans adapt as your balance changes.") } },
]

export default function DoshaTest() {
  const { user } = useAuth()
  const { prefix, lang } = useRouteLocale()
  const url = `https://ayuraai.in${prefix}/dosha-test`
  const title = tr('ui.doshaTest.freeDoshaTestFindYour', 'Free Dosha Test — Find Your Ayurvedic Body Type (Vata, Pitta, Kapha) | Ayura AI')
  const metaDesc = tr('ui.doshaTest.metaDesc', 'Take Ayura AI\'s free dosha test right on the page: 22 questions, no sign-up or email, result in about 4 minutes. Find your Prakriti (Vata, Pitta or Kapha) and what it means for diet, yoga and routine.')

  const jsonLd = {
    '@context': 'https://schema.org',
    '@graph': [
      {
        '@type': 'WebPage',
        '@id': `${url}#webpage`,
        url,
        name: title,
        description: metaDesc,
        isPartOf: { '@id': 'https://ayuraai.in/#website' },
        inLanguage: schemaLang(lang),
      },
      {
        '@type': 'BreadcrumbList',
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Home', item: 'https://ayuraai.in' },
          { '@type': 'ListItem', position: 2, name: tr('ui.doshaPage.crumbTest', 'Dosha test'), item: url },
        ],
      },
      {
        '@type': 'FAQPage',
        '@id': `${url}#faq`,
        mainEntity: FAQS.map(f => ({
          '@type': 'Question',
          name: f.q,
          acceptedAnswer: { '@type': 'Answer', text: f.a },
        })),
      },
    ],
  }

  return (
    <div className="landing-root">
      <Helmet>
        <html lang={lang} />
        <title>{title}</title>
        <meta name="description" content={metaDesc} />
        <link rel="canonical" href={url} />
        {alternateLinks('/dosha-test').map((l) => <link key={l.hrefLang} rel="alternate" hrefLang={l.hrefLang} href={l.href} />)}
        <meta property="og:title" content={title} />
        <meta property="og:description" content={metaDesc} />
        <meta property="og:url" content={url} />
        <meta name="twitter:title" content={title} />
        <meta name="twitter:description" content={metaDesc} />
        <script type="application/ld+json">{JSON.stringify(jsonLd)}</script>
      </Helmet>

      {/* ── NAVBAR ── */}
      <header className="lnd-nav-wrap scrolled">
        <nav className="lnd-nav">
          <Link to="/" className="lnd-brand">
            <div className="lnd-brand-mark-wrap">
              <img src="/favicon.svg" alt={tr('ui.doshaTest.ayuraAiLogo', 'Ayura AI Logo')} className="lnd-brand-mark" />
            </div>
            <span className="lnd-brand-text"><Trans i18nKey="ui.doshaTest.ayura0Ai0" defaults={"Ayura <0>AI</0>"} components={[<span style={{ color: 'var(--ayura-teal)', fontWeight: 800 }} />]} /></span>
          </Link>
          <div className="lnd-nav-actions">
            {user ? (
              <Link to="/dashboard" className="lnd-nav-link">{tr('ui.doshaTest.dashboard', 'Dashboard')}</Link>
            ) : (
              <Link to="/login" className="lnd-nav-link">{tr('ui.doshaTest.signIn', 'Sign In')}</Link>
            )}
            <a href="#take-the-test" className="lnd-cta-pill">{tr('ui.doshaTest.takeTheTestNow', 'Take the test ↓')}</a>
          </div>
        </nav>
      </header>

      {/* ── HERO ── */}
      <section className="dt-hero">
        <span className="lnd-section-kicker">{tr('ui.doshaTest.freeAyurvedicAssessment', 'Free Ayurvedic Assessment')}</span>
        <h1 className="dt-hero-title"><Trans i18nKey="ui.doshaTest.freeDoshaTestDiscoverYour" defaults={"Free Dosha Test — discover your <0>Ayurvedic body type</0>"} components={[<span className="dt-grad" />]} /></h1>
        <p className="dt-hero-sub"><Trans i18nKey="ui.doshaTest.findOutWhetherYouAre" defaults={"Find out whether you are <0>Vata</0>, <1>Pitta</1>, or <2>Kapha</2>. Ayura AI's dosha test reveals your Prakriti — your natural mind-body constitution — and turns it into personalised diet, yoga, daily-routine, and herbal-remedy plans."} components={[<strong />, <strong />, <strong />]} /></p>
        <div className="dt-hero-actions">
          <a href="#take-the-test" className="lnd-cta-main">{tr('ui.doshaTest.startTheFreeTest', 'Start the free test ↓')}</a>
          <a href="#three-doshas" className="lnd-cta-secondary">{tr('ui.doshaTest.learnAboutTheDoshas', 'Learn about the doshas')}</a>
        </div>
        <p className="dt-hero-note">{tr('ui.doshaTest.heroNote', 'About 4 minutes · No sign-up, no email · Result shown right away')}</p>
      </section>

      {/* ── THE TEST ── */}
      <section className="pdq-wrap">
        <PublicDoshaQuiz user={user} doshaPagePrefix={prefix} />
      </section>

      {/* ── WHAT IS A DOSHA TEST ── */}
      <section className="lnd-section dt-intro">
        <h2 className="lnd-section-title">{tr('ui.doshaTest.whatIsADoshaTest', 'What is a dosha test?')}</h2>
        <p className="lnd-section-desc"><Trans i18nKey="ui.doshaTest.inAyurvedaYour0Prakriti" defaults={"In Ayurveda, your <0>Prakriti</0> is your unique constitution — the balance of the three doshas you were born with. A dosha test identifies your dominant dosha so you can eat, move, and live in a way that keeps you balanced. Unlike a generic personality quiz, Ayura AI's test is grounded in the classical <1>Ashtavidha Pariksha</1> and reports how confident the result is."} components={[<strong />, <em />]} /></p>
      </section>

      {/* ── THE THREE DOSHAS ── */}
      <section id="three-doshas" className="lnd-section" style={{ paddingTop: 0 }}>
        <div style={{ textAlign: 'center', marginBottom: 40 }}>
          <span className="lnd-section-kicker">{tr('ui.doshaTest.theFoundations', 'The Foundations')}</span>
          <h2 className="lnd-section-title">{tr('ui.doshaTest.vataPittaKapha', 'Vata, Pitta & Kapha')}</h2>
        </div>
        <div className="dt-dosha-grid">
          {DOSHAS.map(d => {
            const { Icon } = d
            return (
              <article key={d.name} className="dt-dosha-card" style={{ '--dosha': d.color }}>
                <div className="dt-dosha-head">
                  <span className="dt-dosha-icon"><Icon size={22} strokeWidth={2} /></span>
                  <div>
                    <h3 className="dt-dosha-name">{d.name} <span className="dt-dosha-sanskrit">{d.sanskrit}</span></h3>
                    <span className="dt-dosha-elements">{d.elements}</span>
                  </div>
                </div>
                <p className="dt-dosha-summary">{d.summary}</p>
                <div className="dt-dosha-row"><span className="dt-dosha-label balanced">{tr('ui.doshaTest.inBalance', 'In balance')}</span><span>{d.balanced}</span></div>
                <div className="dt-dosha-row"><span className="dt-dosha-label imbalanced">{tr('ui.doshaTest.outOfBalance', 'Out of balance')}</span><span>{d.imbalanced}</span></div>
                <ul className="dt-dosha-traits">
                  {d.traits.map((t, i) => <li key={i}>{t}</li>)}
                </ul>
                <Link to={`${prefix}/${d.name.toLowerCase()}`} className="dt-dosha-more">
                  {tr('ui.doshaTest.moreAbout', 'More about {{name}} →', { name: d.name })}
                </Link>
              </article>
            )
          })}
        </div>
      </section>

      {/* ── HOW IT WORKS ── */}
      <section className="lnd-section" style={{ paddingTop: 0 }}>
        <div style={{ textAlign: 'center', marginBottom: 40 }}>
          <span className="lnd-section-kicker">{tr('ui.doshaTest.howItWorks', 'How it works')}</span>
          <h2 className="lnd-section-title">{tr('ui.doshaTest.howTheAyuraAiDosha', 'How the Ayura AI dosha test works')}</h2>
        </div>
        <div className="dt-steps-grid">
          {STEPS.map((s, i) => {
            const { Icon } = s
            return (
              <div key={i} className="dt-step-card">
                <span className="dt-step-num">{i + 1}</span>
                <span className="dt-step-icon"><Icon size={20} strokeWidth={2} /></span>
                <h3 className="dt-step-title">{s.title}</h3>
                <p className="dt-step-desc">{s.desc}</p>
              </div>
            )
          })}
        </div>
      </section>

      {/* ── BENEFITS ── */}
      <section className="lnd-section" style={{ paddingTop: 0 }}>
        <div style={{ textAlign: 'center', marginBottom: 40 }}>
          <span className="lnd-section-kicker">{tr('ui.doshaTest.whyItMatters', 'Why it matters')}</span>
          <h2 className="lnd-section-title">{tr('ui.doshaTest.whyKnowYourDosha', 'Why know your dosha?')}</h2>
        </div>
        <div className="dt-benefit-grid">
          {BENEFITS.map((b, i) => {
            const { Icon } = b
            return (
              <div key={i} className="dt-benefit-card">
                <span className="dt-benefit-icon"><Icon size={20} strokeWidth={2} /></span>
                <h3 className="dt-benefit-title">{b.title}</h3>
                <p className="dt-benefit-desc">{b.desc}</p>
              </div>
            )
          })}
        </div>
      </section>

      {/* ── FAQ ── */}
      <section id="faq" className="lnd-section" style={{ paddingTop: 0 }}>
        <div style={{ textAlign: 'center', marginBottom: 40 }}>
          <span className="lnd-section-kicker">{tr('ui.doshaTest.questions', 'Questions')}</span>
          <h2 className="lnd-section-title">{tr('ui.doshaTest.doshaTestFaqs', 'Dosha test — FAQs')}</h2>
        </div>
        <div className="lnd-faq-list">
          {FAQS.map((item, i) => (
            <details key={i} className="lnd-faq-item">
              <summary className="lnd-faq-q">
                <span>{item.q}</span>
                <span className="lnd-faq-icon" aria-hidden="true">+</span>
              </summary>
              <p className="lnd-faq-a">{item.a}</p>
            </details>
          ))}
        </div>
      </section>

      {/* ── CTA ── */}
      <section className="lnd-cta-section">
        <div className="lnd-cta-box">
          <h2 className="lnd-cta-box-title">{tr('ui.doshaTest.discoverYourDoshaInMinutes', 'Discover your dosha in minutes')}</h2>
          <p className="lnd-cta-box-desc">
            {tr('ui.doshaTest.ctaBoxDesc', 'Take the free dosha test on this page, then turn your result into personalised Ayurvedic plans for diet, yoga, daily routine, detox and herbal remedies.')}
          </p>
          <div className="lnd-cta-box-actions">
            <a href="#take-the-test" className="lnd-cta-main">{tr('ui.doshaTest.startTheFreeTest', 'Start the free test ↓')}</a>
            {!user && <Link to="/login" className="lnd-cta-secondary">{tr('ui.doshaTest.signIn', 'Sign In')}</Link>}
          </div>
        </div>
      </section>

      {/* ── FOOTER ── */}
      <footer className="dt-footer">
        <div className="dt-footer-inner">
          <Link to="/" className="lnd-brand">
            <img src="/favicon.svg" alt={tr('ui.doshaTest.ayuraAiLogo', 'Ayura AI Logo')} className="lnd-brand-mark" />
            <span className="lnd-brand-text">{tr('ui.doshaTest.ayuraAi', 'Ayura AI')}</span>
          </Link>
          <nav className="dt-footer-links">
            <Link to="/">{tr('ui.doshaTest.home', 'Home')}</Link>
            <Link to="/register">{tr('ui.doshaTest.getStarted', 'Get Started')}</Link>
            <Link to={`${prefix}/vata`}>Vata</Link>
            <Link to={`${prefix}/pitta`}>Pitta</Link>
            <Link to={`${prefix}/kapha`}>Kapha</Link>
            <Link to="/terms">{tr('ui.doshaTest.terms', 'Terms')}</Link>
            <Link to="/privacy">{tr('ui.doshaTest.privacy', 'Privacy')}</Link>
          </nav>
          <p className="dt-footer-copy"><Trans i18nKey="ui.doshaTest.ayuraAiAyurvedicWellnessGuidance" defaults={"© {{value}} Ayura AI. Ayurvedic wellness guidance for informational purposes only — not a substitute for professional medical advice."} values={{ value: new Date().getFullYear() }} /></p>
        </div>
      </footer>
    </div>
  )
}
