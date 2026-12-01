/* Preparing a file for the chat (POST /api/chat/attachments).
 *
 * Photos are re-encoded in the browser: a phone photo is often over the server's
 * 5 MB cap, the vision model gains nothing past ~1600 px, and drawing it to a canvas
 * turns an iPhone HEIC (which Safari can decode) into a JPEG the server accepts.
 * Re-encoding also drops the EXIF block, so a photo's GPS position never leaves
 * the device. Everything else is sent as it is. */

export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024
const MAX_EDGE = 1600

export const ACCEPT = [
  'image/*',
  '.pdf', 'application/pdf',
  '.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  '.txt', 'text/plain',
].join(',')

export function attachmentKind(file) {
  const name = (file.name || '').toLowerCase()
  if (file.type.startsWith('image/') || /\.(heic|heif)$/.test(name)) return 'image'
  if (file.type === 'application/pdf' || name.endsWith('.pdf')) return 'pdf'
  if (name.endsWith('.docx')) return 'docx'
  if (name.endsWith('.doc')) return 'doc'
  if (file.type === 'text/plain' || name.endsWith('.txt')) return 'text'
  return 'other'
}

function loadImage(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file)
    const img = new Image()
    img.onload = () => { URL.revokeObjectURL(url); resolve(img) }
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('decode')) }
    img.src = url
  })
}

/** A JPEG Blob no larger than MAX_EDGE on its long side. */
export async function shrinkImage(file) {
  const img = await loadImage(file)
  const scale = Math.min(1, MAX_EDGE / Math.max(img.naturalWidth, img.naturalHeight))
  const w = Math.max(1, Math.round(img.naturalWidth * scale))
  const h = Math.max(1, Math.round(img.naturalHeight * scale))
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d')
  ctx.fillStyle = '#fff'            // a transparent PNG would otherwise go black
  ctx.fillRect(0, 0, w, h)
  ctx.drawImage(img, 0, 0, w, h)
  const blob = await new Promise(res => canvas.toBlob(res, 'image/jpeg', 0.85))
  if (!blob) throw new Error('encode')
  return blob
}

/** The FormData body for the upload, or throws Error(code) the caller words. */
export async function prepareUpload(file) {
  const kind = attachmentKind(file)
  if (kind === 'doc') throw new Error('doc')
  if (kind === 'other') throw new Error('type')
  const form = new FormData()
  if (kind === 'image') {
    let blob
    try { blob = await shrinkImage(file) } catch { throw new Error('image') }
    const base = (file.name || 'photo').replace(/\.[^.]+$/, '')
    form.append('file', blob, `${base}.jpg`)
  } else {
    if (file.size > MAX_UPLOAD_BYTES) throw new Error('size')
    form.append('file', file, file.name)
  }
  return { form, kind }
}
