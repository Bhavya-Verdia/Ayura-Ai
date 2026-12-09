import { m, AnimatePresence } from 'framer-motion'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../providers/AuthContext'
import { Helmet } from 'react-helmet-async'
import { Eye, EyeOff, Check, Circle } from 'lucide-react'
import { track, trackOnce, EVENTS } from '../lib/analytics'
import './Auth.css'
import { usePrefilledInputs } from '../lib/usePrefilledInputs'

import { tr } from '../lib/tr'
import { Trans } from 'react-i18next'
const GOOGLE_ENABLED  = Boolean(import.meta.env.VITE_GOOGLE_CLIENT_ID)
const GITHUB_ENABLED  = Boolean(import.meta.env.VITE_GITHUB_CLIENT_ID)

async function googleUrl() {
  const { data } = await import('../api/client').then(m => m.authAPI.getGoogleUrl())
  return data.url
}
async function githubUrl() {
  // Hit the server so it sets the httponly `oauth_state` cookie that
  // POST /auth/github validates against (mirrors googleUrl()). Building the
  // URL client-side left the cookie unset → every callback 400'd on CSRF.
  const { data } = await import('../api/client').then(m => m.authAPI.getGithubUrl())
  return data.url
}

// The server's rules (schemas/auth_schema.validate_password_strength), shown while
// typing instead of after a rejected submit.
function passwordChecks(pw) {
  return [
    { key: 'len', ok: pw.length >= 8, label: tr('ui.register.pwRuleLength', 'At least 8 characters') },
    { key: 'letter', ok: /\p{L}/u.test(pw), label: tr('ui.register.pwRuleLetter', 'A letter') },
    { key: 'digit', ok: /\d/.test(pw), label: tr('ui.register.pwRuleDigit', 'A number') },
    { key: 'max', ok: new TextEncoder().encode(pw).length <= 72, label: tr('ui.register.pwRuleMax', 'No more than 72 characters') },
  ]
}

// What kind of failure, for the funnel; never the message or anything typed.
function failureKind(err) {
  if (!err.response) return 'network'
  return err.response.status === 422 ? 'validation' : 'server'
}

export default function Register() {
  const [name,         setName]         = useState('')
  const [email,        setEmail]        = useState('')
  const [password,     setPassword]     = useState('')
  const [showPw,       setShowPw]       = useState(false)
  const [consentGiven, setConsentGiven] = useState(false)
  const [error,        setError]        = useState('')
  const [loading,      setLoading]      = useState(false)
  const [submitted,    setSubmitted]    = useState(false)
  const formRef = useRef(null)
  usePrefilledInputs(formRef, { '#name': setName, '#reg-email': setEmail, '#reg-password': setPassword, 'input[type="checkbox"]': setConsentGiven })
  const { register } = useAuth()
  const checks = passwordChecks(password)
  const passwordOk = checks.every(c => c.ok)

  useEffect(() => { trackOnce('signup_viewed', EVENTS.SIGNUP_VIEWED) }, [])

  async function handleSubmit(e) {
    e.preventDefault(); setError('')
    if (!passwordOk) {
      setError(tr('ui.register.pwRulesUnmet', 'Your password does not meet the rules below it yet.'))
      return
    }
    setLoading(true)
    track(EVENTS.SIGNUP_SUBMITTED, { method: 'email' })
    try {
      await register(name, email, password, consentGiven)
      // Fires before verification — pairs with logged_in to show how many
      // accounts actually make it through the email gate.
      track(EVENTS.SIGNED_UP, { method: 'email' })
      setSubmitted(true)
    }
    catch (err) {
      track(EVENTS.SIGNUP_FAILED, { kind: failureKind(err) })
      let msg = err.response?.data?.detail
      if (Array.isArray(msg)) msg = msg.map(m => m.msg).join(', ')
      setError(msg || 'Failed to create account. Please try again.')
    }
    finally { setLoading(false) }
  }

  return (
    <div className="auth-page">
      <Helmet><title>{tr('ui.register.createAccountAyuraAi', 'Create Account · Ayura AI')}</title></Helmet>

      <div className="auth-center">
        <div className="auth-card">
          {/* Brand */}
          <Link to="/" className="auth-brand">
            <img src="/favicon.svg" alt="" className="auth-brand-logo" />
            <span className="auth-brand-name"><Trans i18nKey="ui.register.ayura0Ai0" defaults={"Ayura <0>AI</0>"} components={[<span />]} /></span>
          </Link>

          {submitted ? (
            <>
              <div className="auth-card-header" style={{ textAlign: 'center' }}>
                <div style={{ fontSize: '2.8rem', marginBottom: '12px' }}>ॐ</div>
                <h1 className="auth-card-title">{tr('ui.register.checkYourInbox', 'Check your inbox')}</h1>
                <p className="auth-card-sub"><Trans i18nKey="ui.register.weSentAVerificationLink" defaults={"We sent a verification link to <0>{{email}}</0>. Click it to activate your account, then sign in."} values={{ email }} components={[<strong style={{ color: 'var(--ayura-teal)' }} />]} /></p>
              </div>
              <div className="auth-links" style={{ marginTop: '8px' }}>
                <p className="auth-links-text"><Trans i18nKey="ui.register.alreadyVerified0SignIn" defaults={"Already verified? <0>Sign in →</0>"} components={[<Link to="/login" className="auth-link" />]} /></p>
              </div>
            </>
          ) : (
            <>
              {/* Title */}
              <div className="auth-card-header">
                <h1 className="auth-card-title"><Trans i18nKey="ui.register.beginYour0Journey0" defaults={"Begin your <0>journey</0>"} components={[<em />]} /></h1>
                <p className="auth-card-sub">{tr('ui.register.createYourFreeAyuraAi', 'Create your free Ayura AI account.')}</p>
              </div>

              {/* Social OAuth */}
              {(GOOGLE_ENABLED || GITHUB_ENABLED) && (
                <div className="auth-social-row">
                  {GOOGLE_ENABLED && (
                    <button className="auth-social-btn"
                      onClick={async e => { e.preventDefault(); try { window.location.href = await googleUrl() } catch { setError(tr('ui.register.googleSignUpFailed', 'Google sign-up failed.')) } }}
                      aria-label={tr('ui.register.signUpWithGoogle', 'Sign up with Google')}>
                      <svg width="17" height="17" viewBox="0 0 24 24">
                        <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"/>
                        <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/>
                        <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"/>
                        <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/>
                      </svg>
                      {tr('ui.register.google', 'Google')}
                    </button>
                  )}
                  {GITHUB_ENABLED && (
                    <button className="auth-social-btn"
                      onClick={async e => { e.preventDefault(); try { window.location.href = await githubUrl() } catch { setError(tr('ui.register.githubSignUpFailed', 'GitHub sign-up failed.')) } }}
                      aria-label={tr('ui.register.signUpWithGithub', 'Sign up with GitHub')}>
                      <svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor">
                        <path d="M12 0C5.37 0 0 5.37 0 12c0 5.3 3.44 9.8 8.21 11.39.6.11.79-.26.79-.58v-2.23c-3.34.73-4.03-1.42-4.03-1.42-.55-1.39-1.33-1.76-1.33-1.76-1.09-.74.08-.73.08-.73 1.2.08 1.84 1.24 1.84 1.24 1.07 1.83 2.81 1.30 3.49 1.00.11-.78.42-1.31.76-1.61-2.67-.30-5.47-1.33-5.47-5.93 0-1.31.47-2.38 1.24-3.22-.12-.30-.54-1.52.12-3.18 0 0 1.01-.32 3.30 1.23a11.5 11.5 0 0 1 3.00-.40c1.02.005 2.05.14 3.00.40 2.29-1.55 3.30-1.23 3.30-1.23.66 1.66.24 2.88.12 3.18.77.84 1.24 1.91 1.24 3.22 0 4.61-2.81 5.63-5.48 5.92.43.37.82 1.10.82 2.22v3.29c0 .32.19.69.80.58C20.57 21.8 24 17.3 24 12c0-6.63-5.37-12-12-12z"/>
                      </svg>
                      {tr('ui.register.github', 'GitHub')}
                    </button>
                  )}
                </div>
              )}
              {(GOOGLE_ENABLED || GITHUB_ENABLED) && (
                <div className="auth-or">{tr('ui.register.orSignUpWithEmail', 'or sign up with email')}</div>
              )}

              {/* Error */}
              <AnimatePresence mode="wait">
                {error && (
                  <m.div className="auth-error" key="err"
                    initial={{ opacity:0, y:-6 }} animate={{ opacity:1, y:0 }}
                    exit={{ opacity:0 }} transition={{ duration:0.20 }}>
                    {error}
                  </m.div>
                )}
              </AnimatePresence>

              <div id="recaptcha-container" />

              {/* Form */}
              <form className="auth-form" onSubmit={handleSubmit} ref={formRef}>
                <div className="auth-field">
                  <label className="auth-label" htmlFor="name">{tr('ui.register.fullName', 'Full name')}</label>
                  <input id="name" className="auth-input" type="text"
                    autoComplete="name"
                    value={name} onChange={e => setName(e.target.value)}
                    placeholder={tr('ui.register.janeDoe', 'Jane Doe')} required />
                </div>

                <div className="auth-field">
                  <label className="auth-label" htmlFor="reg-email">{tr('ui.register.emailAddress', 'Email address')}</label>
                  <input id="reg-email" className="auth-input" type="email"
                    autoComplete="email"
                    value={email} onChange={e => setEmail(e.target.value)}
                    placeholder={tr('ui.register.youExampleCom', 'you@example.com')} required />
                </div>

                <div className="auth-field">
                  <label className="auth-label" htmlFor="reg-password">{tr('ui.register.password', 'Password')}</label>
                  <div className="auth-pw-row">
                    <input id="reg-password" className="auth-input"
                      type={showPw ? 'text' : 'password'}
                      autoComplete="new-password"
                      value={password} onChange={e => setPassword(e.target.value)}
                      aria-describedby="reg-pw-rules"
                      placeholder={tr('ui.register.atLeast8Characters', 'At least 8 characters')} required />
                    <button type="button" className="auth-pw-eye"
                      onClick={() => setShowPw(v => !v)}
                      aria-label={showPw ? tr('ui.register.hidePassword', 'Hide password') : tr('ui.register.showPassword', 'Show password')}
                      aria-pressed={showPw}>
                      {showPw ? <EyeOff size={15} /> : <Eye size={15} />}
                    </button>
                  </div>
                  <ul id="reg-pw-rules" className="auth-pw-rules" aria-live="polite">
                    {checks.filter(c => c.key !== 'max' || !c.ok).map(c => (
                      <li key={c.key} className={c.ok ? 'ok' : ''}>
                        {c.ok ? <Check size={12} strokeWidth={3} aria-hidden="true" /> : <Circle size={10} aria-hidden="true" />}
                        <span>{c.label}</span>
                        <span className="sr-only">{c.ok ? tr('ui.register.pwRuleMet', '(done)') : tr('ui.register.pwRuleNotMet', '(not yet)')}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <label className="auth-consent">
                  <input type="checkbox" checked={consentGiven}
                    onChange={e => setConsentGiven(e.target.checked)} required />
                  <span><Trans i18nKey="ui.register.iAgreeToThe0" defaults={"I agree to the <0>Terms</0> & <1>Privacy Policy</1> and consent to processing of my health data."} components={[<Link to="/terms" className="auth-link" target="_blank" rel="noopener noreferrer" />, <Link to="/privacy" className="auth-link" target="_blank" rel="noopener noreferrer" />]} /></span>
                </label>

                <m.button type="submit" className="auth-submit"
                  disabled={loading || !consentGiven} whileTap={{ scale: 0.97 }}>
                  {loading ? <span className="auth-spinner" /> : tr('ui.register.createAccount', 'Create Account →')}
                </m.button>
              </form>

              <div className="auth-links">
                <p className="auth-disclaimer">
                  {tr('ui.register.ayuraAiProvidesWellnessGuidance', 'Ayura AI provides wellness guidance, not medical care.')}
                </p>
                <p className="auth-links-text"><Trans i18nKey="ui.register.alreadyHaveAnAccount0" defaults={"Already have an account? <0>Sign in →</0>"} components={[<Link to="/login" className="auth-link" />]} /></p>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
