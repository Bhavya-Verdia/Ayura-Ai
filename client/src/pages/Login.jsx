import { m, AnimatePresence } from 'framer-motion'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../providers/AuthContext'
import { Helmet } from 'react-helmet-async'
import { Eye, EyeOff, Mail, KeyRound } from 'lucide-react'
import { authAPI } from '../api/client'
import { track, EVENTS } from '../lib/analytics'
import './Auth.css'
import { usePrefilledInputs } from '../lib/usePrefilledInputs'

import { tr } from '../lib/tr'
import { Trans } from 'react-i18next'
const GOOGLE_ENABLED = Boolean(import.meta.env.VITE_GOOGLE_CLIENT_ID)
const GITHUB_ENABLED = Boolean(import.meta.env.VITE_GITHUB_CLIENT_ID)

async function googleUrl() {
  const { data } = await import('../api/client').then(m => m.authAPI.getGoogleUrl())
  return data.url
}
async function githubUrl() {
  // Must hit the server endpoint so it sets the httponly `oauth_state` cookie
  // that POST /auth/github validates against. Building the URL client-side
  // (with state in sessionStorage) left the cookie unset → every callback
  // 400'd on CSRF. Mirrors googleUrl().
  const { data } = await import('../api/client').then(m => m.authAPI.getGithubUrl())
  return data.url
}

export default function Login() {
  const [email,    setEmail]    = useState('')
  const [password, setPassword] = useState('')
  const [showPw,   setShowPw]   = useState(false)
  const [error,    setError]    = useState('')
  const [loading,  setLoading]  = useState(false)
  const formRef = useRef(null)
  usePrefilledInputs(formRef, { '#email': setEmail, '#password': setPassword })
  const { login, loginWithEmailCode }  = useAuth()
  const navigate   = useNavigate()
  // 'password', or 'code': sign in with a six-digit code emailed to the address.
  const [mode,     setMode]     = useState('password')
  const [codeSent, setCodeSent] = useState(false)
  const [code,     setCode]     = useState('')
  const [notice,   setNotice]   = useState('')
  const [cooldown, setCooldown] = useState(0)

  useEffect(() => {
    if (cooldown <= 0) return undefined
    const t = setTimeout(() => setCooldown(c => c - 1), 1000)
    return () => clearTimeout(t)
  }, [cooldown])

  function switchMode(next) {
    setMode(next); setError(''); setNotice(''); setCode(''); setCodeSent(false)
  }

  async function handleSubmit(e) {
    e.preventDefault(); setError(''); setLoading(true)
    try   { await login(email, password); navigate('/dashboard') }
    catch (err) { setError(err.response?.data?.detail || 'Invalid email or password.') }
    finally { setLoading(false) }
  }

  async function sendCode(e) {
    e?.preventDefault(); setError(''); setNotice(''); setLoading(true)
    try {
      const { data } = await authAPI.requestEmailCode(email.trim())
      setCodeSent(true); setCooldown(60)
      setNotice(data?.message || tr('ui.login.codeSent', 'If an account exists for that address, we have emailed it a sign-in code.'))
      track(EVENTS.LOGIN_CODE_REQUESTED)
    } catch (err) {
      setError(err.response?.data?.detail || tr('ui.login.codeSendFailed', 'Could not send a code. Please try again.'))
    } finally { setLoading(false) }
  }

  async function verifyCode(e) {
    e.preventDefault(); setError(''); setLoading(true)
    try   { await loginWithEmailCode(email.trim(), code); navigate('/dashboard') }
    catch (err) {
      let msg = err.response?.data?.detail
      if (Array.isArray(msg)) msg = tr('ui.login.codeSixDigits', 'The code is six digits.')
      setError(msg || tr('ui.login.codeWrong', 'That code is wrong or has expired.'))
    }
    finally { setLoading(false) }
  }

  return (
    <div className="auth-page">
      <Helmet><title>{tr('ui.login.signInAyuraAi', 'Sign In · Ayura AI')}</title></Helmet>

      <div className="auth-center">
        <div className="auth-card">
          {/* Brand */}
          <Link to="/" className="auth-brand">
            <img src="/favicon.svg" alt="" className="auth-brand-logo" />
            <span className="auth-brand-name"><Trans i18nKey="ui.login.ayura0Ai0" defaults={"Ayura <0>AI</0>"} components={[<span />]} /></span>
          </Link>

          {/* Title */}
          <div className="auth-card-header">
            <h1 className="auth-card-title"><Trans i18nKey="ui.login.welcome0Back0" defaults={"Welcome <0>back</0>"} components={[<em />]} /></h1>
            <p className="auth-card-sub">{tr('ui.login.signInToContinueYour', 'Sign in to continue your wellness journey.')}</p>
          </div>

          {/* Social OAuth */}
          {(GOOGLE_ENABLED || GITHUB_ENABLED) && (
            <div className="auth-social-row">
              {GOOGLE_ENABLED && (
                <button className="auth-social-btn"
                  onClick={async e => { e.preventDefault(); try { window.location.href = await googleUrl() } catch { setError(tr('ui.login.googleLoginFailed', 'Google login failed.')) } }}
                  aria-label={tr('ui.login.signInWithGoogle', 'Sign in with Google')}>
                  <svg width="17" height="17" viewBox="0 0 24 24">
                    <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"/>
                    <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/>
                    <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"/>
                    <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/>
                  </svg>
                  {tr('ui.login.google', 'Google')}
                </button>
              )}
              {GITHUB_ENABLED && (
                <button className="auth-social-btn"
                  onClick={async e => { e.preventDefault(); try { window.location.href = await githubUrl() } catch { setError(tr('ui.login.githubLoginFailed', 'GitHub login failed.')) } }}
                  aria-label={tr('ui.login.signInWithGithub', 'Sign in with GitHub')}>
                  <svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor">
                    <path d="M12 0C5.37 0 0 5.37 0 12c0 5.3 3.44 9.8 8.21 11.39.6.11.79-.26.79-.58v-2.23c-3.34.73-4.03-1.42-4.03-1.42-.55-1.39-1.33-1.76-1.33-1.76-1.09-.74.08-.73.08-.73 1.2.08 1.84 1.24 1.84 1.24 1.07 1.83 2.81 1.30 3.49 1.00.11-.78.42-1.31.76-1.61-2.67-.30-5.47-1.33-5.47-5.93 0-1.31.47-2.38 1.24-3.22-.12-.30-.54-1.52.12-3.18 0 0 1.01-.32 3.30 1.23a11.5 11.5 0 0 1 3.00-.40c1.02.005 2.05.14 3.00.40 2.29-1.55 3.30-1.23 3.30-1.23.66 1.66.24 2.88.12 3.18.77.84 1.24 1.91 1.24 3.22 0 4.61-2.81 5.63-5.48 5.92.43.37.82 1.10.82 2.22v3.29c0 .32.19.69.80.58C20.57 21.8 24 17.3 24 12c0-6.63-5.37-12-12-12z"/>
                  </svg>
                  {tr('ui.login.github', 'GitHub')}
                </button>
              )}
            </div>
          )}
          {(GOOGLE_ENABLED || GITHUB_ENABLED) && (
            <div className="auth-or">{tr('ui.login.orContinueWithEmail', 'or continue with email')}</div>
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

          {/* Form */}
          {mode === 'code' ? (
            <form className="auth-form" onSubmit={codeSent ? verifyCode : sendCode}>
              <div className="auth-field">
                <label className="auth-label" htmlFor="code-email">{tr('ui.login.emailAddress', 'Email address')}</label>
                <input id="code-email" className="auth-input" type="email"
                  autoComplete="email"
                  value={email} onChange={e => { setEmail(e.target.value); setCodeSent(false) }}
                  placeholder={tr('ui.login.youExampleCom', 'you@example.com')} required />
              </div>
              {codeSent && (
                <>
                  {notice && <p className="auth-notice" role="status">{notice}</p>}
                  <div className="auth-field">
                    <label className="auth-label" htmlFor="login-code">{tr('ui.login.sixDigitCode', '6-digit code')}</label>
                    <input id="login-code" className="auth-input auth-code-input"
                      inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6}
                      value={code} onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                      placeholder="123456" required autoFocus />
                  </div>
                </>
              )}
              <m.button type="submit" className="auth-submit"
                disabled={loading || (codeSent && code.length !== 6)} whileTap={{ scale: 0.97 }}>
                {loading ? <span className="auth-spinner" />
                  : codeSent ? tr('ui.login.signIn', 'Sign In →') : tr('ui.login.emailMeACode', 'Email me a code')}
              </m.button>
              {codeSent && (
                <button type="button" className="auth-text-btn" onClick={sendCode} disabled={loading || cooldown > 0}>
                  {cooldown > 0
                    ? tr('ui.login.resendIn', 'Resend code in {{s}}s', { s: cooldown })
                    : tr('ui.login.resendCode', 'Resend code')}
                </button>
              )}
            </form>
          ) : (
            <form className="auth-form" onSubmit={handleSubmit} ref={formRef}>
              <div className="auth-field">
                <label className="auth-label" htmlFor="email">{tr('ui.login.emailAddress', 'Email address')}</label>
                <input id="email" className="auth-input" type="email"
                  autoComplete="email"
                  value={email} onChange={e => setEmail(e.target.value)}
                  placeholder={tr('ui.login.youExampleCom', 'you@example.com')} required />
              </div>

              <div className="auth-field">
                <label className="auth-label" htmlFor="password">{tr('ui.login.password', 'Password')}</label>
                <div className="auth-pw-row">
                  <input id="password" className="auth-input"
                    type={showPw ? 'text' : 'password'}
                    autoComplete="current-password"
                    value={password} onChange={e => setPassword(e.target.value)}
                    placeholder={tr('ui.login.yourPassword', 'Your password')} required />
                  <button type="button" className="auth-pw-eye"
                    onClick={() => setShowPw(v => !v)}
                    aria-label={showPw ? tr('ui.login.hidePassword', 'Hide password') : tr('ui.login.showPassword', 'Show password')}
                    aria-pressed={showPw}>
                    {showPw ? <EyeOff size={15} /> : <Eye size={15} />}
                  </button>
                </div>
              </div>

              <m.button type="submit" className="auth-submit"
                disabled={loading} whileTap={{ scale: 0.97 }}>
                {loading ? <span className="auth-spinner" /> : tr('ui.login.signIn', 'Sign In →')}
              </m.button>
            </form>
          )}

          <button type="button" className="auth-text-btn auth-mode-switch"
            onClick={() => switchMode(mode === 'code' ? 'password' : 'code')}>
            {mode === 'code'
              ? <><KeyRound size={14} /> {tr('ui.login.usePassword', 'Sign in with a password instead')}</>
              : <><Mail size={14} /> {tr('ui.login.useEmailCode', 'Email me a sign-in code instead')}</>}
          </button>

          {/* Links */}
          <div className="auth-links">
            <Link to="/forgot-password" className="auth-forgot">{tr('ui.login.forgotPassword', 'Forgot password?')}</Link>
            <p className="auth-links-text"><Trans i18nKey="ui.login.newHere0CreateAccount" defaults={"New here? <0>Create account →</0>"} components={[<Link to="/register" className="auth-link" />]} /></p>
          </div>
        </div>
      </div>
    </div>
  )
}
