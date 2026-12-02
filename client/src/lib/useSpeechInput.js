/* Speak instead of typing, with the browser's own speech recognition.
 *
 * Chrome, Edge and Safari have it (Safari and Chrome send the audio to Apple's or
 * Google's servers to transcribe it); Firefox does not, and there `supported` is
 * false and the microphone button is not shown. Nothing is recorded by Ayura: the
 * browser returns text, and the text goes into the message box for the user to
 * read and send. */
import { useCallback, useEffect, useRef, useState } from 'react'

const Recognition = typeof window !== 'undefined'
  ? (window.SpeechRecognition || window.webkitSpeechRecognition)
  : undefined

// App language → the recognition locale. Indian English, since the app's users are.
const LOCALES = {
  en: 'en-IN', hi: 'hi-IN', kn: 'kn-IN', ta: 'ta-IN',
  sa: 'hi-IN',   // no Sanskrit recogniser; Hindi shares the script
  es: 'es-ES', fr: 'fr-FR', de: 'de-DE', zh: 'zh-CN',
}

export function useSpeechInput({ language, onText }) {
  const [listening, setListening] = useState(false)
  const [error, setError] = useState(null)
  const recRef = useRef(null)
  const onTextRef = useRef(onText)
  useEffect(() => { onTextRef.current = onText }, [onText])

  const stop = useCallback(() => {
    recRef.current?.stop()
  }, [])

  const start = useCallback(() => {
    if (!Recognition || recRef.current) return
    setError(null)
    const rec = new Recognition()
    rec.lang = LOCALES[(language || 'en').slice(0, 2)] || 'en-IN'
    rec.interimResults = true
    rec.continuous = true
    let finalText = ''
    rec.onresult = (e) => {
      let interim = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i]
        if (r.isFinal) finalText += r[0].transcript
        else interim += r[0].transcript
      }
      onTextRef.current?.(finalText + interim)
    }
    rec.onerror = (e) => {
      // "no-speech" and "aborted" are a silence or a tap on stop, not a failure.
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') setError('permission')
      else if (e.error === 'network') setError('network')
      else if (e.error !== 'no-speech' && e.error !== 'aborted') setError('other')
    }
    rec.onend = () => {
      recRef.current = null
      setListening(false)
    }
    recRef.current = rec
    try {
      rec.start()
      setListening(true)
    } catch {
      recRef.current = null
      setError('other')
    }
  }, [language])

  useEffect(() => () => recRef.current?.abort(), [])

  return { supported: Boolean(Recognition), listening, error, start, stop }
}
