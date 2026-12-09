import axios from 'axios'
import { toast } from 'sonner'

// Internal keys for clearing legacy sessionStorage/localStorage entries
const ACCESS_TOKEN_KEY = 'access_token'
const REFRESH_TOKEN_KEY = 'refresh_token'

/**
 * No-op: auth is now handled exclusively via HTTP-only cookies set by the server.
 * Kept for API compatibility; does NOT write tokens to any browser storage.
 */
export function setAuthTokens(_accessToken, _refreshToken) {
  // Intentionally empty — cookies are set server-side (httponly, secure)
}

/** Clear any legacy tokens that may exist in storage from older versions. */
export function clearAuthTokens() {
  localStorage.removeItem(ACCESS_TOKEN_KEY)
  localStorage.removeItem(REFRESH_TOKEN_KEY)
  sessionStorage.removeItem(ACCESS_TOKEN_KEY)
  sessionStorage.removeItem(REFRESH_TOKEN_KEY)
}

const API = axios.create({
  baseURL: import.meta.env.VITE_API_URL || '/api',
  headers: { 'Content-Type': 'application/json' },
  withCredentials: true, // HTTP-only cookies are sent automatically
})

// No Authorization header needed — the ayura_access cookie is sent automatically.
// This interceptor is intentionally removed.


/**
 * FastAPI returns a 422 `detail` as a LIST of error objects, not a string.
 * Every call site does `setError(err.response?.data?.detail || '…')` and renders
 * that straight into JSX — and an array of objects thrown at React throws
 * "Objects are not valid as a React child", which takes out the whole page via
 * the ErrorBoundary. That is how one unselected onboarding tile turned into
 * "Something went wrong." with the form (and everything typed into it) gone,
 * instead of "Please choose your primary wellness goal."
 *
 * Flatten it once, here, so no call site can hit that again.
 */
function flattenErrorDetail(data) {
  const detail = data?.detail
  if (typeof detail === 'string' || detail == null) return
  const one = (e) => {
    if (typeof e === 'string') return e
    const field = Array.isArray(e?.loc)
      ? e.loc.filter((p) => p !== 'body' && typeof p === 'string').join('.')
      : ''
    const msg = e?.msg || e?.message || 'Invalid value'
    return field ? `${field}: ${msg}` : msg
  }
  data.detail = Array.isArray(detail) ? detail.map(one).join(' · ') : one(detail)
}

let isRefreshing = false
let refreshSubscribers = []

function subscribeTokenRefresh(cb) {
  refreshSubscribers.push(cb)
}

function onRefreshed(token) {
  refreshSubscribers.forEach((cb) => cb(token))
  refreshSubscribers = []
}

// Auto-refresh on 401 — cookies handle token passing automatically
API.interceptors.response.use(
  (res) => res,
  async (err) => {
    flattenErrorDetail(err.response?.data)
    const originalRequest = err.config
    const isAuthRequest = originalRequest?.url?.includes('/auth/')
    const isProfileBootstrap = originalRequest?.url?.includes('/profile/me')

    if (err.response?.status === 401 && originalRequest && !originalRequest._retry && !isAuthRequest) {
      if (isRefreshing) {
        return new Promise((resolve) => {
          subscribeTokenRefresh(() => resolve(API(originalRequest)))
        })
      }

      originalRequest._retry = true
      isRefreshing = true

      try {
        // Refresh token is in the HTTP-only cookie; just POST with credentials
        await axios.post(`${API.defaults.baseURL}/auth/refresh`, {}, { withCredentials: true })
        isRefreshing = false
        onRefreshed()
        return API(originalRequest)
      } catch (refreshError) {
        isRefreshing = false
        clearAuthTokens()
        if (!isProfileBootstrap) window.dispatchEvent(new CustomEvent('auth-expired'))
        return Promise.reject(refreshError)
      }
    }

    // Cancelled/aborted requests (unmounts, navigation) are not failures.
    if (axios.isCancel(err) || err.code === 'ERR_CANCELED') {
      return Promise.reject(err)
    }

    // Global error feedback — 5xx server errors and network failures only.
    // 4xx errors (validation, conflicts, not found) are handled per-component.
    if (!err.response) {
      // On mobile the first requests often fire while the radio is still
      // waking (doze, Wi-Fi↔data switch), which can take a few seconds;
      // retry idempotent GETs with backoff before declaring a network problem.
      const retryDelays = [1200, 2500]
      const attempt = originalRequest?._netRetries || 0
      if (originalRequest && originalRequest.method === 'get' && attempt < retryDelays.length &&
          navigator.onLine !== false) {
        originalRequest._netRetries = attempt + 1
        await new Promise((resolve) => setTimeout(resolve, retryDelays[attempt]))
        return API(originalRequest)
      }
      // When genuinely offline the OfflineBanner is already visible.
      if (navigator.onLine !== false) {
        toast.error('Network error — please check your connection.', { id: 'network-error' })
      }
    } else if (err.response.status >= 500) {
      const detail = err.response.data?.detail || 'Server error. Please try again.'
      // Keyed by message: identical errors from parallel boot requests collapse
      // into one toast; distinct messages still show separately.
      toast.error(detail, { id: `server-error-${detail}` })
    }

    return Promise.reject(err)
  }
)

// ── Auth ──────────────────────────────────────
export const authAPI = {
  register:           (data)  => API.post('/auth/register', data),
  login:              (data)  => API.post('/auth/login', data),
  getGoogleUrl:       ()      => API.get('/auth/google/url'),
  getGithubUrl:       ()      => API.get('/auth/github/url'),
  google:             (data)  => API.post('/auth/google', data),
  github:             (data)  => API.post('/auth/github', data),
  sendOtp:            (data)  => API.post('/auth/send-otp', data),
  verifyOtp:          (data)  => API.post('/auth/verify-otp', data),
  requestEmailCode:   (email) => API.post('/auth/email-code/request', { email }),
  verifyEmailCode:    (email, code) => API.post('/auth/email-code/verify', { email, code }),
  refresh:            (token) => API.post('/auth/refresh', { refresh_token: token }),
  forgotPassword:     (email) => API.post('/auth/forgot-password', { email }),
  resetPassword:      (token, newPassword) => API.post('/auth/reset-password', { token, new_password: newPassword }),
  verifyEmail:        (token) => API.post('/auth/verify-email', { token }),
  resendVerification: (email) => API.post('/auth/resend-verification', { email }),
  logout:             ()      => API.post('/auth/logout'),
}

// ── Profile ────────────────────────────────────
// No account needed: the dosha test on /dosha-test.
export const publicAPI = {
  doshaPreview: (data) => API.post('/public/dosha-preview', data),
}

export const profileAPI = {
  getMe:           ()     => API.get('/profile/me'),
  updateMe:        (data) => API.put('/profile/me', data),
  doshaAssessment: (data) => API.post('/profile/dosha-assessment', data),
  vikritiCheckIn:  (data) => API.post('/profile/vikriti-checkin', data),
  planFeedback:    (data) => API.post('/profile/plan-feedback', data),
  doshaValidation: (data) => API.post('/profile/dosha-validation', data),
  tongueAssessment: (file) => {
    const fd = new FormData()
    fd.append('file', file)
    return API.post('/profile/tongue-assessment', fd, { headers: { 'Content-Type': 'multipart/form-data' } })
  },
  uploadAvatar:    (file) => {
    const formData = new FormData()
    formData.append('file', file)
    return API.post('/profile/avatar', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  changePassword:  (currentPassword, newPassword) =>
    API.patch('/profile/password', { current_password: currentPassword, new_password: newPassword }),
}

// ── Plans ──────────────────────────────────────
export const plansAPI = {
  generate:           (mode = 'agentic') => API.post('/plans/generate', { mode }),
  adapt:              (feedback, previousPlanId = null, mode = 'agentic') => API.post('/plans/generate', { mode, feedback, previous_plan_id: previousPlanId }),
  getLatest:          ()      => API.get('/plans/latest'),
  starterRoutine:     ()      => API.post('/plans/routine/starter', {}, { timeout: 90000 }),
  weekLoad:           ()      => API.get('/plans/week-load'),
  freshness:          ()      => API.get('/plans/freshness'),
  getHistory:         (limit = 20, beforeId = null) => API.get('/plans/history', { params: { limit, ...(beforeId ? { before_id: beforeId } : {}) } }),
  rate:               (planId, data) => API.post(`/plans/${planId}/rating`, data),
  getSeasonal:        ()      => API.get('/plans/seasonal'),
  generateMeditation: (params) => API.get('/plans/meditation', { params }),
  checkInteractions:  (herbs, medications = null) => API.post('/plans/interaction-check', { herbs, ...(medications !== null ? { medications } : {}) }),
  reportReaction:     (planType, { item, reaction, severity = 'moderate' }) => API.post(`/plans/${planType}/report-reaction`, { item, reaction, severity }),
  getJobStatus:       (jobId) => API.get(`/plans/job/${jobId}`),
  // Remedies are symptom-driven: the engine matches `symptoms[]` against the KB's
  // own ids, so the picker loads its vocabulary from the KB rather than reusing
  // the plain-language onboarding/check-in labels.
  getRemedySymptoms:  ()      => API.get('/plans/remedy-symptoms'),
  generateRemedies:   ({ symptoms, severity = {}, duration = {} }) =>
                        API.post('/plans/remedies', { symptoms, severity, duration }),
  generateMedicines:  (forceRegenerate = false) => API.post('/plans/medicines', { force_regenerate: forceRegenerate }),
  // Move a routine slot (time 'HH:MM'), leave it out ('off'), or put it back (null).
  setRoutineTime:     (body) => API.put('/plans/routine/schedule', body),
  // The user's own items in their routine: { title, time, duration_minutes, category, days, note }.
  addRoutineItem:     (item) => API.post('/plans/routine/items', item),
  updateRoutineItem:  (id, item) => API.put(`/plans/routine/items/${id}`, item),
  deleteRoutineItem:  (id) => API.delete(`/plans/routine/items/${id}`),
  // Display-only translation of a diet plan; the plan itself stays the checked English.
  translateDiet:      (planId, lang) => API.post('/plans/diet/translate', { plan_id: planId, lang }),
  rebuildDiet:        (planId) => API.post('/plans/diet/rebuild', { plan_id: planId }),
}

// ── Meal log ───────────────────────────────────
// What was eaten of the diet plan; the next plan reads it (services/diet_log.py).
export const mealsAPI = {
  getLogs:       (planId) => API.get('/meals/logs', { params: { plan_id: planId } }),
  log:           (entry)  => API.post('/meals/logs', entry),
  getAdaptation: ()       => API.get('/meals/adaptation'),
  // Another dish from the plan in place of one meal; `undo` puts the original back.
  replace:       (body)   => API.post('/meals/replace', body),
  getCheckins:   (planId) => API.get('/meals/checkins', { params: { plan_id: planId } }),
  checkin:       (body)   => API.post('/meals/checkins', body),
}

// ── Preferences ────────────────────────────────
export const preferencesAPI = {
  getAll:             () => API.get('/preferences'),
  getFeature:         (feature) => API.get(`/preferences/${feature}`),
  saveFeature:        (feature, data) => API.post(`/preferences/${feature}`, data),
}

// ── Workout logs (gym) ─────────────────────────
// One entry per (plan, week, day, exercise); logging again replaces it and an
// empty set list removes it. Feeds the next block's loads.
export const workoutsAPI = {
  log:     (data)   => API.post('/workouts/logs', data),
  list:    (planId) => API.get('/workouts/logs', { params: { plan_id: planId } }),
  summary: (planId) => API.get('/workouts/summary', { params: { plan_id: planId } }),
  checkin:  (data)   => API.post('/workouts/checkins', data),
  checkins: (planId) => API.get('/workouts/checkins', { params: { plan_id: planId } }),
  adjustments: (planId, week) => API.get('/workouts/adjustments', { params: { plan_id: planId, week } }),
  blocks:   ()       => API.get('/workouts/blocks'),
  levelUp:  ()       => API.post('/workouts/level-up'),
}

// ── Progress ───────────────────────────────────
export const progressAPI = {
  log:        (data)         => API.post('/progress/log', data),
  getSummary: ()             => API.get('/progress/summary'),
  getLogs:    (limit = 30)   => API.get('/progress/logs', { params: { limit } }),
}

// ── Lab results ────────────────────────────────
export const labsAPI = {
  catalogue: ()     => API.get('/labs/catalogue'),
  list:      ()     => API.get('/labs'),
  planEffects: ()   => API.get('/labs/plan-effects'),
  add:       (data) => API.post('/labs', data),
  remove:    (id)   => API.delete(`/labs/${id}`),
  read:      (file) => {
    const fd = new FormData()
    fd.append('file', file)
    return API.post('/labs/read', fd, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 90000 })
  },
  bulk:      (data) => API.post('/labs/bulk', data),
}

// ── Streaks & badges ───────────────────────────
export const rewardsAPI = {
  get:      () => API.get('/rewards'),
  markSeen: () => API.post('/rewards/seen'),
}

// ── WhatsApp ───────────────────────────────────
export const whatsappAPI = {
  status:   ()     => API.get('/whatsapp/status'),
  start:    (data) => API.post('/whatsapp/start', data),
  verify:   (code) => API.post('/whatsapp/verify', { code }),
  settings: (data) => API.put('/whatsapp/settings', data),
  stop:     ()     => API.delete('/whatsapp'),
}

// ── Export ─────────────────────────────────────
export const exportAPI = {
  pdf: () => API.get('/export/pdf', { responseType: 'blob' }),
  // day: 'all' (the week), 'today', or 0-6 (Monday-Sunday)
  routinePdf: (day = 'all') => API.get('/export/routine-pdf', { params: { day }, responseType: 'blob' }),
  csv: () => API.get('/export/csv', { responseType: 'blob' }),
}

// ── Notifications ──────────────────────────────
export const notificationsAPI = {
  list:        (offset = 0, limit = 50) => API.get('/notifications', { params: { offset, limit } }),
  unreadCount: ()   => API.get('/notifications/unread-count'),
  markRead:    (id) => API.put(`/notifications/${id}/read`),
  markAllRead: ()   => API.post('/notifications/mark-all-read'),
  remove:      (id) => API.delete(`/notifications/${id}`),
  clearAll:    ()   => API.delete('/notifications'),
}

export const remindersAPI = {
  list:   (offset = 0, limit = 50) => API.get('/reminders', { params: { offset, limit } }),
  create: (data) => API.post('/reminders', data),
  update: (id, data) => API.put(`/reminders/${id}`, data),
  remove: (id) => API.delete(`/reminders/${id}`),
}

export const privacyAPI = {
  exportData:    () => API.get('/privacy/export'),
  deleteAccount: () => API.delete('/privacy/account'),
}

export const adminAPI = {
  summary:  (token) => API.get('/admin/summary', { headers: { 'X-Admin-Token': token } }),
  users:    (token) => API.get('/admin/users', { headers: { 'X-Admin-Token': token } }),
  feedback: (token) => API.get('/admin/feedback', { headers: { 'X-Admin-Token': token } }),
  chatRatings: (token) => API.get('/admin/chat-ratings', { headers: { 'X-Admin-Token': token } }),
  metrics:  (token) => API.get('/health/metrics', { headers: { 'X-Admin-Token': token } }),
}

// ── Community Feed ─────────────────────────────
export const communityAPI = {
  list:       (offset = 0, limit = 20) => API.get('/community', { params: { offset, limit } }),
  create:     (content) => API.post('/community', { content }),
  toggleLike: (postId) => API.post(`/community/${postId}/like`),
  report:     (postId, reason = '') => API.post(`/community/${postId}/report`, { reason }),
  remove:     (postId) => API.delete(`/community/${postId}`),
  listComments:  (postId) => API.get(`/community/${postId}/comments`),
  addComment:    (postId, content) => API.post(`/community/${postId}/comments`, { content }),
  removeComment: (commentId) => API.delete(`/community/comments/${commentId}`),
}

// ── Feedback ───────────────────────────────────
export const feedbackAPI = {
  submit: (data) => API.post('/feedback', data),
}

export default API
