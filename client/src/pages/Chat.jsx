import React, { useState, useEffect, useRef, useCallback } from 'react';
import client from '../api/client';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { m, AnimatePresence } from 'framer-motion';
import { Bot, Send, Sparkles, AlertTriangle, Loader2, Zap, Copy, Check, ChevronDown, Leaf, Soup, ClipboardList, Lightbulb, AlarmClock, Plus, Trash2, MessagesSquare, Paperclip, Mic, MicOff, X, FileText, Image as ImageIcon, ThumbsUp, ThumbsDown, CheckCircle2 } from 'lucide-react';
import { useQueryClient } from '@tanstack/react-query';
import { tr } from '../lib/tr'
import { Trans, useTranslation } from 'react-i18next'
import { ACCEPT, prepareUpload } from '../lib/chatAttachments'
import { useSpeechInput } from '../lib/useSpeechInput'
import './Dashboard.css';
import './Chat.css';

const SUGGESTION_GROUPS = [
  {
    category: 'Wellness', Icon: Leaf,
    prompts: ['What should a Vata dosha eat today?', 'Give me a morning Ayurvedic routine'],
  },
  {
    category: 'Remedies', Icon: Soup,
    prompts: ['I have joint pain — what helps?', 'Natural remedy for better sleep'],
  },
  {
    category: 'Plans', Icon: ClipboardList,
    prompts: ['Explain my panchakarma detox plan', 'How do I adapt my gym plan?'],
  },
  {
    category: 'Insight', Icon: Lightbulb,
    prompts: ['What is my dominant dosha?', 'How do seasons affect Vata?'],
  },
]

// "Today", "Yesterday", a weekday within the week, then the date.
function formatSessionDate(iso) {
  if (!iso) return ''
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`)
  if (Number.isNaN(d.getTime())) return ''
  const days = Math.floor((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86400000)
  if (days <= 0) return 'Today'
  if (days === 1) return 'Yesterday'
  if (days < 7) return d.toLocaleDateString([], { weekday: 'long' })
  return d.toLocaleDateString([], { day: 'numeric', month: 'short' })
}

function formatMsgTime(ts) {
  if (!ts) return ''
  return new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

// What a failed upload or microphone says. Codes come from prepareUpload and
// useSpeechInput; a server refusal arrives as its own sentence.
function attachError(code) {
  switch (code) {
    case 'doc':   return tr('ui.chat.attachErrDoc', 'Old Word (.doc) files can\'t be read. Save it as .docx or PDF and attach that.')
    case 'type':  return tr('ui.chat.attachErrType', 'Attach a photo, a PDF, a Word (.docx) or a text file.')
    case 'size':  return tr('ui.chat.attachErrSize', 'That file is larger than 5 MB.')
    case 'image': return tr('ui.chat.attachErrImage', 'That photo couldn\'t be opened. Try a JPEG or PNG.')
    default:      return tr('ui.chat.attachErrUpload', 'The file couldn\'t be uploaded. Please try again.')
  }
}

function micError(code) {
  if (code === 'permission') return tr('ui.chat.micErrPermission', 'Microphone access is blocked. Allow it in your browser settings to speak your message.')
  if (code === 'network') return tr('ui.chat.micErrNetwork', 'Voice input needs an internet connection.')
  return tr('ui.chat.micErrOther', 'Voice input stopped. Tap the microphone to try again.')
}

function AttachmentChip({ attachment }) {
  const Icon = attachment.kind === 'image' ? ImageIcon : FileText
  return (
    <span className="chat-attachment-chip">
      <Icon size={13} strokeWidth={2} aria-hidden="true" />
      <span className="chat-attachment-name">{attachment.name}</span>
    </span>
  )
}

function TypingDots() {
  return (
    <div className="chat-typing-dots">
      <span /><span /><span />
    </div>
  );
}

const hasEmergency = (content) => content?.toLowerCase().includes('urgency: emergency') || content?.toLowerCase().includes('consult a doctor');
const hasAdapted   = (content) => content?.toLowerCase().includes('plan_adapted: true') || content?.toLowerCase().includes('plan updated');

/**
 * One message row, memoised on the message object.
 *
 * Streaming rewrites `messages` on every chunk (many times a second), and each
 * AI bubble runs the full remark/micromark markdown pipeline. Rendering the
 * list inline meant every chunk re-parsed the markdown of EVERY message in the
 * conversation — cost growing with history length, on the device least able to
 * absorb it. Only the last message's object identity actually changes per
 * chunk, so React.memo confines the work to that one bubble.
 */
const ChatMessage = React.memo(function ChatMessage({ msg, idx, copied, onCopy, onRate }) {
  const isUser      = msg.role === 'user';
  const isEmergency = !isUser && hasEmergency(msg.content);
  const isAdapted   = !isUser && hasAdapted(msg.content);

  return (
    <div className={`chat-bubble-row ${isUser ? 'user' : 'ai'}`}>
      {!isUser && (
        <div className="chat-ai-avatar">
          <Zap size={14} strokeWidth={2.5} />
        </div>
      )}
      <div className="chat-bubble-wrapper">
        {isEmergency && (
          <div className="chat-bubble-alert">
            <AlertTriangle size={14} strokeWidth={2.5} />
            {tr('ui.chat.pleaseConsultADoctorImmediately', 'Please consult a doctor immediately.')}
          </div>
        )}
        {isAdapted && (
          <div className="chat-bubble-success">
            <Sparkles size={14} strokeWidth={2.5} />
            {tr('ui.chat.yourDailyPlanHasBeen', 'Your daily plan has been updated!')}
          </div>
        )}

        <div className={`chat-bubble ${isUser ? 'user' : 'ai'}`}>
          {msg.typing && !msg.content ? (
            <TypingDots />
          ) : isUser ? (
            <>
              {msg.attachment && <AttachmentChip attachment={msg.attachment} />}
              {msg.content}
            </>
          ) : (
            <div className="chat-markdown">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {msg.content || ''}
              </ReactMarkdown>
            </div>
          )}
        </div>

        {!isUser && msg.status && !msg.content && (
          <div className="ai-status-indicator">
            <Loader2 size={14} strokeWidth={2} />
            {msg.status}
          </div>
        )}
        {!isUser && !msg.typing && msg.content && (
          <button
            className="chat-copy-btn"
            onClick={() => onCopy(msg.content, idx)}
            title={tr('ui.chat.copyMessage', 'Copy message')}
            aria-label={tr('ui.chat.copyMessage', 'Copy message')}
          >
            {copied
              ? <><Check size={12} strokeWidth={2.5} />{' '}{tr('ui.chat.copied', 'Copied')}</>
              : <><Copy size={12} strokeWidth={2} />{' '}{tr('ui.chat.copy', 'Copy')}</>}
          </button>
        )}
        {!isUser && !msg.typing && msg.content && msg.id && (
          <span className="chat-rate" role="group" aria-label={tr('ui.chat.rateReply', 'Was this reply helpful?')}>
            <button
              type="button"
              className={`chat-rate-btn${msg.feedback === 'up' ? ' active' : ''}`}
              aria-pressed={msg.feedback === 'up'}
              aria-label={tr('ui.chat.helpful', 'Helpful')}
              title={tr('ui.chat.helpful', 'Helpful')}
              onClick={() => onRate(idx, msg, msg.feedback === 'up' ? null : 'up')}
            ><ThumbsUp size={12} strokeWidth={2} /></button>
            <button
              type="button"
              className={`chat-rate-btn${msg.feedback === 'down' ? ' active' : ''}`}
              aria-pressed={msg.feedback === 'down'}
              aria-label={tr('ui.chat.notHelpful', 'Not helpful')}
              title={tr('ui.chat.notHelpful', 'Not helpful')}
              onClick={() => onRate(idx, msg, msg.feedback === 'down' ? null : 'down')}
            ><ThumbsDown size={12} strokeWidth={2} /></button>
          </span>
        )}
        {!isUser && msg.actions && (msg.actions.reminders?.length > 0 || msg.actions.plansAdapting?.length > 0 || msg.actions.logged?.length > 0) && (
          <div className="chat-action-chips">
            {msg.actions.reminders?.map((r, i) => (
              <span key={`rem-${i}`} className="chat-action-chip chat-action-chip--reminder"><Trans i18nKey="ui.chat.n0ReminderSetAt" defaults={"<0/> Reminder set — {{title}} at {{time}}"} values={{ title: r.title, time: r.time }} components={[<AlarmClock size={12} strokeWidth={2} />]} /></span>
            ))}
            {msg.actions.logged?.map((kind) => (
              <span key={`log-${kind}`} className="chat-action-chip chat-action-chip--reminder">
                <CheckCircle2 size={12} strokeWidth={2} />{' '}
                {kind === 'meal' ? tr('ui.chat.mealLogged', 'Meal logged') : tr('ui.chat.workoutLogged', 'Workout logged')}
              </span>
            ))}
            {msg.actions.plansAdapting?.map((p, i) => (
              <span key={`pln-${i}`} className="chat-action-chip chat-action-chip--plan"><Trans i18nKey="ui.chat.n0RegeneratingYourPlan" defaults={"<0/> Regenerating your {{p}} plan…"} values={{ p }} components={[<Sparkles size={12} strokeWidth={2} />]} /></span>
            ))}
          </div>
        )}
        {!msg.typing && msg.timestamp && (
          <span className="chat-bubble-time">{formatMsgTime(msg.timestamp)}</span>
        )}
      </div>
    </div>
  );
});

export default function Chat() {
  const queryClient = useQueryClient();
  const [messages, setMessages]       = useState([]);
  const [inputValue, setInputValue]   = useState('');
  const [isLoading, setIsLoading]     = useState(false);
  const [sessionId, setSessionId]     = useState(null);
  const [sessions, setSessions]       = useState([]);
  const [showList, setShowList]       = useState(false);   // the chat list, on a phone
  const [confirmDelete, setConfirmDelete] = useState(null);
  const openTokenRef   = useRef(0);
  const [copiedIdx, setCopiedIdx]     = useState(null);
  const [showScrollFab, setShowScrollFab] = useState(false);
  const inputRef       = useRef(null);
  const historyRef     = useRef(null);
  const wsRef          = useRef(null);
  const fileRef        = useRef(null);
  // { status: 'uploading' | 'ready' | 'error', name, kind, id?, error? }
  const [attachment, setAttachment] = useState(null);
  const uploadTokenRef = useRef(0);
  const { i18n } = useTranslation();
  const dictationBaseRef = useRef('');
  const speech = useSpeechInput({
    language: i18n.language,
    onText: (text) => {
      const base = dictationBaseRef.current;
      setInputValue(base ? `${base} ${text}` : text);
    },
  });
  const toggleMic = () => {
    if (speech.listening) { speech.stop(); return; }
    dictationBaseRef.current = inputValue.trim();
    speech.start();
  };

  const pickFile = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';              // choosing the same file again still fires
    if (!file) return;
    const token = ++uploadTokenRef.current;
    setAttachment({ status: 'uploading', name: file.name, kind: null });
    try {
      const { form } = await prepareUpload(file);
      const { data } = await client.post('/chat/attachments', form, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 90000 });
      if (token !== uploadTokenRef.current) return;
      setAttachment({ status: 'ready', name: data.name, kind: data.kind, id: data.attachment_id, truncated: data.truncated });
      inputRef.current?.focus();
    } catch (err) {
      if (token !== uploadTokenRef.current) return;
      const server = err?.response?.data?.detail;
      setAttachment({ status: 'error', name: file.name, error: typeof server === 'string' ? server : attachError(err?.message) });
    }
  };
  const clearAttachment = () => { uploadTokenRef.current++; setAttachment(null); };

  // Close any in-flight WebSocket when the component unmounts
  useEffect(() => {
    return () => {
      if (wsRef.current && wsRef.current.readyState < WebSocket.CLOSING) {
        wsRef.current.close()
      }
    }
  }, [])

  // ── Conversations ──
  // Every chat is stored server-side (chat_sessions + chat_messages); the page
  // used to open only the newest one, with no way back to the others and no way
  // to start afresh.
  const loadSessions = useCallback(async () => {
    try {
      const { data } = await client.get('/chat/sessions');
      const list = Array.isArray(data) ? data : [];
      setSessions(list);
      return list;
    } catch (error) {
      console.error('Failed to load chats', error);
      return null;
    }
  }, []);

  // A reply still streaming belongs to the chat it was asked in. Dropping the
  // socket's identity first makes its handlers ignore the rest of it.
  const stopStreaming = useCallback(() => {
    const ws = wsRef.current;
    wsRef.current = null;
    if (ws && ws.readyState < WebSocket.CLOSING) ws.close();
    setIsLoading(false);
  }, []);

  const openSession = useCallback(async (sid) => {
    stopStreaming();
    setShowList(false);
    setConfirmDelete(null);
    setSessionId(sid);
    setMessages([]);
    const token = ++openTokenRef.current;
    try {
      const { data: history } = await client.get(`/chat/sessions/${sid}`);
      if (token === openTokenRef.current) setMessages(Array.isArray(history) ? history : []);
    } catch (error) {
      console.error('Failed to load chat', error);
    }
  }, [stopStreaming]);

  const newChat = () => {
    stopStreaming();
    openTokenRef.current++;
    setSessionId(null);
    setMessages([]);
    setShowList(false);
    setConfirmDelete(null);
    inputRef.current?.focus();
  };

  const deleteSession = async (sid) => {
    setConfirmDelete(null);
    try {
      await client.delete(`/chat/sessions/${sid}`);
    } catch (error) {
      console.error('Failed to delete chat', error);
      return;
    }
    const list = await loadSessions();
    if (sid === sessionId) {
      if (list && list.length > 0) openSession(list[0].session_id);
      else newChat();
    }
  };

  useEffect(() => {
    (async () => {
      const list = await loadSessions();
      if (list && list.length > 0) openSession(list[0].session_id);
    })();
  }, [loadSessions, openSession]);

  // Auto-scroll to bottom unless user has scrolled up.
  //
  // Scroll the history element directly instead of scrollIntoView on a
  // sentinel: scrollIntoView walks up and scrolls EVERY ancestor scroller,
  // including the app shell's, which on a phone yanked the whole page.
  //
  // And jump instantly while a reply streams. Chunks land many times a second;
  // `behavior: 'smooth'` restarts its animation on each one, so the list never
  // settles — it reads as vibrating, and it fights the user's own scrolling.
  // The smooth glide is kept for the discrete case (a completed message).
  useEffect(() => {
    if (showScrollFab) return;
    const el = historyRef.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior: isLoading ? 'auto' : 'smooth' });
  }, [messages, showScrollFab, isLoading]);

  // Auto-resize textarea
  useEffect(() => {
    if (inputRef.current) {
      inputRef.current.style.height = 'auto';
      inputRef.current.style.height = Math.min(inputRef.current.scrollHeight, 180) + 'px';
    }
  }, [inputValue]);

  // Scroll FAB visibility
  useEffect(() => {
    const el = historyRef.current;
    if (!el) return;
    const onScroll = () => {
      const dist = el.scrollHeight - el.scrollTop - el.clientHeight;
      setShowScrollFab(dist > 120);
    };
    el.addEventListener('scroll', onScroll, { passive: true });
    return () => el.removeEventListener('scroll', onScroll);
  }, []);

  const handleSend = (content) => {
    const sending = attachment?.status === 'ready' ? attachment : null;
    if ((!content.trim() && !sending) || isLoading || attachment?.status === 'uploading') return;
    if (speech.listening) speech.stop();
    const shown = content.trim() || tr('ui.chat.lookAtAttachment', "Please look at what I've attached.");
    // eslint-disable-next-line react-hooks/purity
    const userMessage = { role: 'user', content: shown, timestamp: Date.now(),
      attachment: sending ? { name: sending.name, kind: sending.kind } : undefined };
    setMessages(prev => [...prev, userMessage]);
    setInputValue('');
    setAttachment(null);
    setIsLoading(true);

    const activeSession = sessionId || crypto.randomUUID();
    if (!sessionId) setSessionId(activeSession);

    const apiBase = import.meta.env.VITE_API_URL || '/api';
    let wsUrl;
    if (apiBase.startsWith('http')) {
      wsUrl = `${apiBase.replace(/^http/, 'ws')}/chat/ws/${activeSession}`;
    } else {
      // Relative base path — derive ws(s):// from current page origin
      const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      wsUrl = `${wsProtocol}//${window.location.host}${apiBase}/chat/ws/${activeSession}`;
    }

    const ws = new WebSocket(wsUrl);
    wsRef.current = ws;
    let currentMessage = '';

    setMessages(prev => [...prev, { role: 'ai', content: '', sources: [], status: 'Thinking…', typing: true, timestamp: Date.now() }]);

    ws.onopen = () => {
      ws.send(sending ? JSON.stringify({ content: shown, attachment_id: sending.id }) : content);
    };

    ws.onmessage = (event) => {
      if (wsRef.current !== ws) return;   // the user moved to another chat
      try {
        const data = JSON.parse(event.data);
        if (data.type === 'error') {
          // A refusal (rate limit, daily allowance, expired attachment) used to be
          // dropped here, leaving "Thinking…" on screen until the socket closed.
          setMessages(prev => {
            const arr = [...prev];
            arr[arr.length - 1] = { ...arr[arr.length - 1], content: data.message, status: null, typing: false };
            return arr;
          });
          setIsLoading(false);
          ws.close();
        } else if (data.type === 'status') {
          setMessages(prev => {
            const arr = [...prev];
            arr[arr.length - 1] = { ...arr[arr.length - 1], status: data.message };
            return arr;
          });
        } else if (data.type === 'chunk') {
          currentMessage += data.content;
          setMessages(prev => {
            const arr = [...prev];
            arr[arr.length - 1] = { ...arr[arr.length - 1], content: currentMessage, status: null, typing: false };
            return arr;
          });
        } else if (data.type === 'actions') {
          // A meal or workout logged from chat moves the streak.
          if (data.logged?.length) queryClient.invalidateQueries({ queryKey: ['rewards'] });
          setMessages(prev => {
            const arr = [...prev];
            arr[arr.length - 1] = {
              ...arr[arr.length - 1],
              actions: {
                reminders: data.reminders_set || [],
                plansAdapting: data.plans_adapting || [],
                logged: data.logged || [],
              },
            };
            return arr;
          });
        } else if (data.type === 'done') {
          setMessages(prev => {
            const arr = [...prev];
            arr[arr.length - 1] = { ...arr[arr.length - 1], sources: data.sources || [], typing: false,
              id: data.message_id || null };
            return arr;
          });
          setIsLoading(false);
          ws.close();
          loadSessions();   // a new chat now has a title; this one moves to the top
        }
      } catch (err) {
        console.error('WS parse error', err);
      }
    };

    ws.onerror = (err) => {
      if (wsRef.current !== ws) return;
      console.error('WebSocket error:', err);
      setMessages(prev => {
        const arr = [...prev];
        if (arr[arr.length - 1].status === 'Thinking…') {
          arr[arr.length - 1] = { ...arr[arr.length - 1], content: 'Sorry, I am having trouble connecting to the server.', status: null, typing: false };
        }
        return arr;
      });
      setIsLoading(false);
    };

    ws.onclose = () => {
      if (wsRef.current !== ws) return;
      setMessages(prev => {
        const arr = [...prev];
        if (arr[arr.length - 1].status === 'Thinking…') {
          arr[arr.length - 1] = { ...arr[arr.length - 1], content: 'Connection closed unexpectedly. Please try again.', status: null, typing: false };
        }
        return arr;
      });
      setIsLoading(false);
    };
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    handleSend(inputValue);
  };

  // Stable identity: ChatMessage is memoised on its props, so a new function
  // here every render would defeat the memo and re-render every bubble.
  // Optimistic: the thumbs flip at once and flip back if the save fails.
  const rateMessage = useCallback(async (idx, msg, rating) => {
    if (!msg?.id) return
    const previous = msg.feedback ?? null
    const set = (value) => setMessages(prev => prev.map((m, i) => (i === idx && m.id === msg.id ? { ...m, feedback: value } : m)))
    set(rating)
    try {
      await client.post(`/chat/messages/${msg.id}/feedback`, { rating })
    } catch (error) {
      console.error('Failed to save rating', error)
      set(previous)
    }
  }, []);

  const copyMessage = useCallback((content, idx) => {
    navigator.clipboard.writeText(content).catch(() => {});
    setCopiedIdx(idx);
    setTimeout(() => setCopiedIdx(null), 1600);
  }, []);

  return (
    <div className="chat-page-root">
      <header className="chat-header">
        <div className="chat-header-icon">
          <Zap size={24} strokeWidth={2.5} />
        </div>
        <div className="chat-header-text">
          <h1 className="chat-header-title">{tr('ui.chat.healthAiAssistant', 'Health AI Assistant')}</h1>
          <p className="chat-header-subtitle">{tr('ui.chat.askQuestionsReportSymptomsOr', 'Ask questions, report symptoms, or request personalised plan adaptations.')}</p>
        </div>
        {/* On a phone the chat list is a panel; these open it and start afresh. */}
        <div className="chat-header-actions">
          <button type="button" className="chat-header-btn" onClick={() => setShowList(v => !v)}
                  aria-expanded={showList} aria-controls="chat-sidebar">
            <MessagesSquare size={18} strokeWidth={2} />{' '}{tr('ui.chat.chats', 'Chats')}
          </button>
          <button type="button" className="chat-header-btn" onClick={newChat} aria-label={tr('ui.chat.newChat', 'New chat')}>
            <Plus size={18} strokeWidth={2.25} />
          </button>
        </div>
      </header>

      <div className="chat-body">
      <aside id="chat-sidebar" className={`chat-sidebar ${showList ? 'open' : ''}`} aria-label={tr('ui.chat.yourChats', 'Your chats')}>
        <button type="button" className="chat-new-btn" onClick={newChat}>
          <Plus size={16} strokeWidth={2.25} />{' '}{tr('ui.chat.newChat', 'New chat')}
        </button>
        <div className="chat-session-list">
          {sessions.length === 0 && <p className="chat-session-empty">{tr('ui.chat.yourChatsWillAppearHere', 'Your chats will appear here.')}</p>}
          {sessions.map(s => {
            const title = s.title || s.preview || 'New chat';
            const active = s.session_id === sessionId;
            return (
              <div key={s.session_id} className={`chat-session-item${active ? ' active' : ''}`}>
                {confirmDelete === s.session_id ? (
                  <div className="chat-session-confirm" role="group" aria-label={tr('ui.chat.deleteChat', 'Delete chat: {{title}}', { title })}>
                    <span>{tr('ui.chat.deleteThisChat', 'Delete this chat?')}</span>
                    <button type="button" className="danger" onClick={() => deleteSession(s.session_id)}>{tr('ui.chat.delete', 'Delete')}</button>
                    <button type="button" onClick={() => setConfirmDelete(null)}>{tr('ui.chat.cancel', 'Cancel')}</button>
                  </div>
                ) : (
                  <>
                    <button type="button" className="chat-session-open" onClick={() => openSession(s.session_id)}
                            aria-current={active ? 'true' : undefined}>
                      <span className="chat-session-title">{title}</span>
                      <span className="chat-session-date">{formatSessionDate(s.updated_at)}</span>
                    </button>
                    <button type="button" className="chat-session-delete" onClick={() => setConfirmDelete(s.session_id)}
                            aria-label={tr('ui.chat.deleteChat', 'Delete chat: {{title}}', { title })} title={tr('ui.chat.deleteChat2', 'Delete chat')}>
                      <Trash2 size={14} strokeWidth={2} />
                    </button>
                  </>
                )}
              </div>
            );
          })}
        </div>
      </aside>
      {showList && <div className="chat-sidebar-scrim" onClick={() => setShowList(false)} aria-hidden="true" />}

      <div className={`chat-canvas${attachment || speech.error ? ' has-composer-note' : ''}`} style={{ position: 'relative' }}>
        <div className="chat-history" ref={historyRef}>
          {messages.length === 0 && (
            <div className="chat-empty-state">
              <div className="chat-empty-icon-wrap">
                <Sparkles size={40} strokeWidth={1.5} />
              </div>
              <h2 className="chat-empty-title">{tr('ui.chat.askAyuraAnything', 'Ask Ayura anything')}</h2>
              <p className="chat-empty-sub">{tr('ui.chat.yourPersonalAiWellnessAdvisor', 'Your personal AI wellness advisor — ask about your plans, symptoms, dosha, or daily routine.')}</p>
              <div className="chat-suggestion-groups">
                {SUGGESTION_GROUPS.map(group => (
                  <div key={group.category} className="chat-suggestion-group">
                    <div className="chat-suggestion-group-header">
                      <span style={{ display: 'inline-flex', color: 'var(--ayura-teal)' }}><group.Icon size={15} strokeWidth={2} /></span>
                      {group.category}
                    </div>
                    {group.prompts.map(p => (
                      <button key={p} onClick={() => handleSend(p)}>{p}</button>
                    ))}
                  </div>
                ))}
              </div>
              {/* The paperclip opens the device's own picker, which lists no
                  supported types, and a phone shows no tooltip — so say it here. */}
              <p className="chat-empty-hint">
                <span><Paperclip size={14} strokeWidth={2} aria-hidden="true" />{' '}{tr('ui.chat.hintAttach', 'Attach a photo, PDF or Word file')}</span>
                {speech.supported && (
                  <span><Mic size={14} strokeWidth={2} aria-hidden="true" />{' '}{tr('ui.chat.hintSpeak', 'or speak your question')}</span>
                )}
              </p>
            </div>
          )}

          {messages.map((msg, idx) => (
            <ChatMessage
              key={idx}
              msg={msg}
              idx={idx}
              copied={copiedIdx === idx}
              onCopy={copyMessage}
              onRate={rateMessage}
            />
          ))}
        </div>

        {/* Scroll-to-bottom FAB */}
        <AnimatePresence>
          {showScrollFab && (
            <m.button
              className="chat-scroll-fab"
              initial={{ opacity: 0, scale: 0.8 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.8 }}
              transition={{ duration: 0.2 }}
              onClick={() => {
                setShowScrollFab(false);
                historyRef.current?.scrollTo({ top: historyRef.current.scrollHeight, behavior: 'smooth' });
              }}
              aria-label={tr('ui.chat.scrollToBottom', 'Scroll to bottom')}
            >
              <ChevronDown size={18} strokeWidth={2.5} />
            </m.button>
          )}
        </AnimatePresence>

        <form className="chat-input-area" onSubmit={handleSubmit}>
          {attachment && (
            <div className={`chat-attachment-pending ${attachment.status}`} role="status">
              {attachment.status === 'uploading'
                ? <Loader2 size={14} strokeWidth={2} className="chat-spin" aria-hidden="true" />
                : attachment.status === 'error'
                  ? <AlertTriangle size={14} strokeWidth={2} aria-hidden="true" />
                  : attachment.kind === 'image' ? <ImageIcon size={14} strokeWidth={2} aria-hidden="true" /> : <FileText size={14} strokeWidth={2} aria-hidden="true" />}
              <span className="chat-attachment-name">{attachment.name}</span>
              <span className="chat-attachment-note">
                {attachment.status === 'uploading' && tr('ui.chat.attachReading', 'Reading…')}
                {attachment.status === 'error' && attachment.error}
                {attachment.status === 'ready' && attachment.truncated && tr('ui.chat.attachTruncated', 'Long file: only the first part will be read.')}
              </span>
              <button type="button" className="chat-attachment-remove" onClick={clearAttachment}
                      aria-label={tr('ui.chat.removeAttachment', 'Remove attachment')}>
                <X size={14} strokeWidth={2.25} />
              </button>
            </div>
          )}
          {speech.error && !speech.listening && <p className="chat-mic-error" role="alert">{micError(speech.error)}</p>}
          <div className="chat-input-wrapper">
            <input ref={fileRef} type="file" accept={ACCEPT} onChange={pickFile} hidden />
            <button type="button" className="chat-tool-btn" onClick={() => fileRef.current?.click()}
                    disabled={isLoading || attachment?.status === 'uploading'}
                    aria-label={tr('ui.chat.attachFile', 'Attach a photo, PDF or Word file')}
                    title={tr('ui.chat.attachFile', 'Attach a photo, PDF or Word file')}>
              <Paperclip size={18} strokeWidth={2} />
            </button>
            <textarea
              ref={inputRef}
              className="chat-text-input"
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSubmit(e); }
              }}
              placeholder={speech.listening
                ? tr('ui.chat.listening', 'Listening… speak now')
                : tr('ui.chat.howAreYouFeelingToday', 'How are you feeling today? (Shift+Enter for new line)')}
              disabled={isLoading}
              rows={1}
            />
            {speech.supported && (
              <button type="button" className={`chat-tool-btn${speech.listening ? ' listening' : ''}`} onClick={toggleMic}
                      disabled={isLoading} aria-pressed={speech.listening}
                      aria-label={speech.listening ? tr('ui.chat.stopDictation', 'Stop voice input') : tr('ui.chat.startDictation', 'Speak your message')}
                      title={speech.listening ? tr('ui.chat.stopDictation', 'Stop voice input') : tr('ui.chat.startDictation', 'Speak your message')}>
                {speech.listening ? <MicOff size={18} strokeWidth={2} /> : <Mic size={18} strokeWidth={2} />}
              </button>
            )}
            <button type="submit" className="chat-send-btn"
                    disabled={isLoading || attachment?.status === 'uploading' || (!inputValue.trim() && attachment?.status !== 'ready')}
                    aria-label={tr('ui.chat.sendMessage', 'Send message')}>
              <Send size={18} strokeWidth={2.5} />
            </button>
          </div>
        </form>
      </div>
      </div>
    </div>
  );
}
