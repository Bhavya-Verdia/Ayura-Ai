import React, { Suspense, useEffect, useState } from 'react'
import { Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { m, useReducedMotion } from 'framer-motion'
import { Toaster } from 'sonner'
import { useAuth } from './providers/AuthContext'
import { useTheme } from './providers/ThemeProvider'
import LoadingScreen from './components/LoadingScreen'
import ShellSkeleton from './components/ShellSkeleton'
import ScrollToTop from './components/ScrollToTop'
import ErrorBoundary from './components/ErrorBoundary'
import NoiseOverlay from './components/NoiseOverlay'
import VitalBackground from './components/VitalBackground'
import AmbientMeditation from './components/AmbientMeditation'
import { useKeyboardShortcuts } from './hooks/useKeyboardShortcuts'
import useLowPowerMode from './hooks/useLowPowerMode'
import ReloadPrompt from './components/ReloadPrompt'
import OfflineBanner from './components/OfflineBanner'
import { trackPageview } from './lib/analytics'
import { isReturningUser } from './lib/sessionHint'
import { useTranslation } from 'react-i18next'
import { Landing, DoshaTest, Login, Register, Terms, Privacy, About, DoshaPage, hydration } from './lib/snapshotPages'

// Lazy like the pages: the app shell (sidebar, command palette, feedback
// widget + Dashboard.css) is only for authenticated users — statically
// importing it shipped ~38KB of render-blocking CSS/JS to every anonymous
// Landing visitor.
//
// The import functions are named so the same module URL can be requested ahead
// of time (see warmAppShell below) — React.lazy exposes no preload of its own,
// and re-writing the specifier inline would be a second, easy-to-desync copy.
const importMainLayout = () => import('./layouts/MainLayout')
const importDashboard = () => import('./pages/Dashboard')
const MainLayout = React.lazy(importMainLayout)
const GoogleCallback = React.lazy(() => import('./pages/GoogleCallback'))
const GithubCallback = React.lazy(() => import('./pages/GithubCallback'))

const Onboarding = React.lazy(() => import('./pages/Onboarding'))
const Dashboard = React.lazy(importDashboard)
const Settings = React.lazy(() => import('./pages/Settings'))
const ForgotPassword = React.lazy(() => import('./pages/ForgotPassword'))
const ResetPassword = React.lazy(() => import('./pages/ResetPassword'))
const VerifyEmail = React.lazy(() => import('./pages/VerifyEmail'))
const Admin = React.lazy(() => import('./pages/Admin'))
const NotFound = React.lazy(() => import('./pages/NotFound'))
const Remedies = React.lazy(() => import('./pages/Remedies'))
const HealthTimeline = React.lazy(() => import('./pages/HealthTimeline'))
const CheckIn = React.lazy(() => import('./pages/CheckIn'))
const Chat = React.lazy(() => import('./pages/Chat'))
const Community = React.lazy(() => import('./pages/Community'))
const DoshaQuiz = React.lazy(() => import('./pages/DoshaQuiz'))
const Notifications = React.lazy(() => import('./pages/Notifications'))
const Reminders = React.lazy(() => import('./pages/Reminders'))
const InteractionChecker = React.lazy(() => import('./pages/InteractionChecker'))
const Progress = React.lazy(() => import('./pages/Progress'))

// NO filter/blur in entrance variants — ever. An animated (or lingering
// blur(0px)) filter puts the ENTIRE page in one giant GPU render surface,
// which composites EMPTY for a frame on hover/selection/scroll invalidation:
// the app-wide flicker of 2026-07. Opacity+y read nearly identically.
const pageVariants = {
  initial: { opacity: 0, y: 16 },
  animate: { opacity: 1, y: 0 },
}

const pageVariantsReduced = {
  initial: { opacity: 0 },
  animate: { opacity: 1 },
}

// 0.38s read as a lag on entry rather than as polish: with the same easing, most
// of that duration is the last few pixels of the slide, long after the text is
// legible. 0.24s keeps the identical motion (fade + 16px rise, same curve) and
// settles ~140ms sooner on every public-route entry.
const pageTransition      = { duration: 0.24, ease: [0.16, 1, 0.3, 1] }
const pageTransitionFast  = { duration: 0.15 }

function PageWrapper({ children, inLayout = false }) {
  const prefersReducedMotion = useReducedMotion()
  const lowPower = useLowPowerMode()
  // Phones get the SAME route entrance as the laptop (opacity + 16px slide) so
  // navigation feels consistent across devices. This variant never animates a
  // filter/blur (only opacity + transform), so it's cheap on mobile GPUs too —
  // the reason the old touch downgrade existed no longer applies. Only an
  // explicit OS "reduce motion" preference falls back to the plain fade.
  const cheap = prefersReducedMotion || lowPower
  // Over a prerendered snapshot the page is already on screen: no entrance.
  const [adoptingSnapshot] = useState(() => hydration.active)
  useEffect(() => { hydration.active = false }, [])

  // Both branches render <main>, not a div: this is the skip-link's target on
  // every route, and as a div it was a jump destination with no landmark — so
  // every page except Landing (which had its own <main>) failed
  // landmark-one-main and gave screen-reader users no "main" region to jump to.
  // Landing's and Admin's inner <main> were demoted to divs to keep exactly one.
  //
  // Inside the app shell, MainLayout already animates route changes and owns
  // the Suspense boundary (with route-aware skeleton fallbacks). A second
  // motion div + Suspense here would double the entrance animation and steal
  // the fallback (full-screen spinner instead of skeletons) — so render just
  // the skip-link landmark.
  if (inLayout) {
    return (
      <main id="main-content" tabIndex={-1}>
        {children}
      </main>
    )
  }

  return (
    <m.main
      variants={cheap ? pageVariantsReduced : pageVariants}
      initial={adoptingSnapshot ? false : 'initial'}
      animate="animate"
      transition={cheap ? pageTransitionFast : pageTransition}
      className="fill-viewport"
      id="main-content"
      tabIndex={-1}
    >
      <Suspense fallback={<LoadingScreen />}>
        {children}
      </Suspense>
    </m.main>
  )
}

function PrivateRoute({ children, requireOnboardingComplete = false }) {
  const { user, loading } = useAuth()
  // A silhouette of the shell, not a spinner: this gate guards the app shell
  // specifically, so the layout it is standing in for is known. Only the routes
  // that actually render MainLayout get this — the other guards below keep the
  // spinner, because a dashboard silhouette in front of a login form or the
  // onboarding wizard would be promising the wrong screen.
  if (loading) return <ShellSkeleton />
  if (!user) return <Navigate to="/login" replace />

  if (requireOnboardingComplete && !user.onboarding_complete) {
    return <Navigate to="/onboarding" replace />
  }
  return children
}

function AdminRoute({ children }) {
  const { user, loading } = useAuth()
  if (loading) return <LoadingScreen />
  if (!user || !user.is_admin) return <Navigate to="/dashboard" replace />
  return children
}

function OnboardingRoute({ children }) {
  const { user, profile, loading } = useAuth()
  const location = useLocation()

  if (loading) return <LoadingScreen />
  if (!user) return <Navigate to="/login" replace />
  // Allow re-entry if navigated explicitly (Settings page can link here)
  const isRetake = new URLSearchParams(location.search).get('retake') === 'true'
  if (user.onboarding_complete && location.pathname === '/onboarding' && !isRetake) {
    // Finishing onboarding flips onboarding_complete while this route is still
    // mounted, so this redirect fires in the same tick as the wizard's own
    // navigate('/dosha-quiz') — and won. Every user onboarded since 2026-06-27
    // landed on the dashboard with no Prakriti assessment behind their plans.
    // Somebody who has not been assessed belongs in the assessment either way.
    const assessed = Boolean(profile?.prakriti_locked || profile?.dosha_scores)
    return <Navigate to={assessed ? '/dashboard' : '/dosha-quiz'} replace />
  }
  return children
}

function PublicRoute({ children }) {
  const { user, loading } = useAuth()
  if (loading) return <LoadingScreen />
  if (user) {
    return user.onboarding_complete ? <Navigate to="/dashboard" replace /> : <Navigate to="/onboarding" replace />
  }
  return children
}

// Auth + onboarding routes that get the ambient meditation background (floating
// Om/figure icons in the gutters around the centred form card). Landing and the
// data-dense app screens are intentionally excluded — their content stacks at
// low z-index and would collide with the glyph layer.
const CALM_BG_ROUTES = new Set([
  '/login', '/register', '/forgot-password', '/reset-password', '/verify-email', '/onboarding',
])

export default function App() {
  const { i18n } = useTranslation()
  const location = useLocation()
  const { theme } = useTheme()
  useKeyboardShortcuts()

  useEffect(() => {
    window.scrollTo(0, 0)
  }, [location.pathname])

  // Start the app shell's chunks alongside the /profile/me request instead of
  // after it. Every guarded route renders a spinner until auth resolves, and
  // only THEN mounts MainLayout — which only then mounts Dashboard — so a cold
  // authed load was three serial round-trips deep before any content painted
  // (measured on a throttled phone: profile 1.17s → MainLayout 1.36s →
  // Dashboard 1.61s → content 1.86s).
  //
  // Not gated on `user`, deliberately — waiting for it is the whole problem.
  // The localStorage hint keeps anonymous first-time visitors from paying for
  // chunks they will not use; see lib/sessionHint.js on why that is safe.
  // Fired at normal priority, not requestIdleCallback: the point is to occupy
  // the network while it is otherwise idle waiting on the profile response.
  useEffect(() => {
    if (!isReturningUser()) return
    importMainLayout().catch(() => {})
    importDashboard().catch(() => {})
  }, [])

  // Pathname only, deliberately: location.search carries password-reset and
  // email-verification tokens on some routes, and those must not reach a
  // third party. All app routes are static paths, so the path alone is
  // already free of user ids.
  useEffect(() => {
    trackPageview(location.pathname)
  }, [location.pathname])

  return (
    <>
      <a href="#main-content" className="skip-link">Skip to content</a>
      <VitalBackground />
      {/* Ground-up, flicker-safe replacement for the retired MeditationCanvas —
          CSS-only drifting Om/figure glyphs, desktop-only (self-gated), on calm
          routes. See AmbientMeditation.css for the anti-flicker rationale. */}
      {CALM_BG_ROUTES.has(location.pathname) && <AmbientMeditation />}
      <ErrorBoundary>
        {/* Catches the lazy MainLayout itself; pages inside it fall to nearer
            boundaries (MainLayout's skeletons / PageWrapper's spinner). */}
        <Suspense fallback={<LoadingScreen />}>
          {/* Keyed on the language: screen strings are read through `tr` (lib/tr.js),
              not a hook, so a language change has to re-render every screen. */}
          <Routes location={location} key={i18n.language}>
            <Route path="/" element={<PageWrapper><Landing /></PageWrapper>} />
            <Route path="/login" element={<PublicRoute><PageWrapper><Login /></PageWrapper></PublicRoute>} />
            <Route path="/register" element={<PublicRoute><PageWrapper><Register /></PageWrapper></PublicRoute>} />
            <Route path="/forgot-password" element={<PageWrapper><ForgotPassword /></PageWrapper>} />
            <Route path="/reset-password" element={<PageWrapper><ResetPassword /></PageWrapper>} />
            <Route path="/verify-email" element={<PageWrapper><VerifyEmail /></PageWrapper>} />
            <Route path="/dosha-test" element={<PageWrapper><DoshaTest /></PageWrapper>} />
            <Route path="/vata" element={<PageWrapper><DoshaPage dosha="vata" /></PageWrapper>} />
            <Route path="/pitta" element={<PageWrapper><DoshaPage dosha="pitta" /></PageWrapper>} />
            <Route path="/kapha" element={<PageWrapper><DoshaPage dosha="kapha" /></PageWrapper>} />
            {/* German copies of the public SEO pages (lib/routeLocale.js). */}
            <Route path="/de/dosha-test" element={<PageWrapper><DoshaTest /></PageWrapper>} />
            <Route path="/de/vata" element={<PageWrapper><DoshaPage dosha="vata" /></PageWrapper>} />
            <Route path="/de/pitta" element={<PageWrapper><DoshaPage dosha="pitta" /></PageWrapper>} />
            <Route path="/de/kapha" element={<PageWrapper><DoshaPage dosha="kapha" /></PageWrapper>} />
            <Route path="/terms" element={<PageWrapper><Terms /></PageWrapper>} />
            <Route path="/privacy" element={<PageWrapper><Privacy /></PageWrapper>} />
            <Route path="/about" element={<PageWrapper><About /></PageWrapper>} />
            <Route path="/admin" element={<AdminRoute><PageWrapper><Admin /></PageWrapper></AdminRoute>} />
            <Route path="/auth/google/callback" element={<GoogleCallback />} />
            <Route path="/auth/github/callback" element={<GithubCallback />} />
            <Route path="/onboarding" element={<OnboardingRoute><PageWrapper><Onboarding /></PageWrapper></OnboardingRoute>} />
            
            <Route element={<PrivateRoute requireOnboardingComplete><MainLayout /></PrivateRoute>}>
              <Route path="/dashboard/*" element={<PageWrapper inLayout><Dashboard /></PageWrapper>} />
              <Route path="/progress" element={<PageWrapper inLayout><Progress /></PageWrapper>} />
              <Route path="/remedies" element={<PageWrapper inLayout><Remedies /></PageWrapper>} />
              <Route path="/timeline" element={<PageWrapper inLayout><HealthTimeline /></PageWrapper>} />
              <Route path="/checkin" element={<PageWrapper inLayout><CheckIn /></PageWrapper>} />
              <Route path="/chat" element={<PageWrapper inLayout><Chat /></PageWrapper>} />
              <Route path="/settings" element={<PageWrapper inLayout><Settings /></PageWrapper>} />
              <Route path="/community" element={<PageWrapper inLayout><Community /></PageWrapper>} />
              <Route path="/dosha-quiz" element={<PageWrapper inLayout><DoshaQuiz /></PageWrapper>} />
              <Route path="/notifications" element={<PageWrapper inLayout><Notifications /></PageWrapper>} />
              <Route path="/reminders" element={<PageWrapper inLayout><Reminders /></PageWrapper>} />
              <Route path="/interaction-check" element={<PageWrapper inLayout><InteractionChecker /></PageWrapper>} />
            </Route>
            
            <Route path="*" element={<PageWrapper><NotFound /></PageWrapper>} />
          </Routes>
        </Suspense>
      </ErrorBoundary>
    <ScrollToTop />
    {/* Static grain (feTurbulence baked into a 220px tiled data-URI) — a single
        static paint, safe to keep on. */}
    <NoiseOverlay />
    <OfflineBanner />
    <ReloadPrompt />
    <Toaster
        position="top-right"
        theme={theme || 'dark'}
        toastOptions={{
          style: {
            background: 'var(--glass-bg)',
            border: '1px solid var(--border-light)',
            color: 'var(--ayura-ink)',
            fontFamily: 'var(--font-ui)',
            backdropFilter: 'blur(24px)',
          },
          className: 'ayura-toast',
        }}
        richColors
      />
    </>
  )
}
