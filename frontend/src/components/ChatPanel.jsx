import { useEffect, useRef } from 'react'
import { FileDown, Globe, Menu, Paperclip, SendHorizontal, Upload } from 'lucide-react'
import Message, { BotAvatar } from './Message'
import { longDate } from '../utils'

// Conversation area: header, messages, composer.
export default function ChatPanel({
  chat, messages, status, health, sending, draft, setDraft, onSend,
  webSearch, onToggleWeb, onUploadClick, onExport, canExport, onOpenMenu,
  hasFiles, suggestions,
}) {
  const scrollRef = useRef(null)

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages, status])

  const online = health?.status === 'ok' && health?.llm_configured
  const statusText = !health || health.status !== 'ok'
    ? 'Backend offline'
    : !health.llm_configured ? 'LLM key missing in backend/.env'
    : health.llm_backup ? `${health.llm_model} · ${health.llm_backup} as backup` : health.llm_model

  const submit = () => {
    const q = draft.trim()
    if (q && !sending) { onSend(q); setDraft('') }
  }

  return (
    <section className="flex min-w-0 flex-1 flex-col bg-white">
      {/* Header */}
      <header className="flex items-center gap-3 border-b border-line px-4 py-3 sm:px-6">
        <button onClick={onOpenMenu} className="rounded-lg p-1.5 hover:bg-canvas lg:hidden" aria-label="Open menu">
          <Menu size={21} />
        </button>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[15px] font-extrabold">{chat?.title || 'New chat'}</div>
          <div className="flex min-w-0 items-center gap-1.5 text-[11.5px] font-semibold text-ink/50">
            <span className={`h-2 w-2 shrink-0 rounded-full ${online ? 'bg-emerald-500' : 'bg-amber-400'}`} />
            <span className="truncate" title={health?.llm_models?.join(' → ')}>{statusText}</span>
          </div>
        </div>
        <button onClick={onExport} disabled={!canExport} title="Export this chat as PDF"
          className="flex items-center gap-1.5 rounded-xl border-2 border-ink bg-lime px-2.5 py-1.5 text-[12.5px] font-bold shadow-[2px_2px_0_#111] transition hover:bg-lime-strong disabled:cursor-not-allowed disabled:border-ink/20 disabled:bg-transparent disabled:text-ink/30 disabled:shadow-none sm:px-3">
          <FileDown size={16} /> <span className="hidden sm:inline">Export PDF</span>
        </button>
      </header>

      {/* Messages */}
      <div ref={scrollRef} className="scroll-thin flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-4xl px-3 py-5 sm:px-6">
          {messages.length > 0 && (
            <div className="mb-5 text-center text-[12px] font-semibold text-ink/40">{longDate(messages[0].created_at || Date.now())}</div>
          )}
          <div className="space-y-6">
            {messages.length === 0 && (
              <EmptyState hasFiles={hasFiles} onUploadClick={onUploadClick} suggestions={suggestions} onPick={setDraft} />
            )}
            {messages.map((m) => <Message key={m.id} message={m} status={status} />)}
          </div>
        </div>
      </div>

      {/* Composer */}
      <div className="mx-auto w-full max-w-4xl px-3 pb-4 sm:px-6">
        <div className="flex items-end gap-1.5 rounded-2xl border border-line bg-canvas p-2 focus-within:border-ink/30 focus-within:bg-white">
          <button onClick={onToggleWeb} disabled={!health?.web_search_available}
            title={health?.web_search_available ? 'Use web search for this message' : 'Web search needs TAVILY_API_KEY in backend/.env'}
            className={`flex h-9 shrink-0 items-center gap-1.5 rounded-xl px-2.5 text-[12px] font-bold transition disabled:cursor-not-allowed disabled:opacity-40
              ${webSearch ? 'bg-lime text-ink ring-1 ring-ink' : 'text-ink/55 hover:bg-ink/5'}`}>
            <Globe size={17} /> <span className="hidden sm:inline">Web {webSearch ? 'ON' : 'OFF'}</span>
          </button>
          <Composer draft={draft} setDraft={setDraft} onSubmit={submit} />
          <button onClick={onUploadClick} title="Upload files" aria-label="Upload files"
            className="grid h-9 w-9 shrink-0 place-items-center rounded-xl text-ink/55 hover:bg-ink/5">
            <Paperclip size={18} />
          </button>
          <button onClick={submit} disabled={sending || !draft.trim()} title="Send" aria-label="Send"
            className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-ink text-lime transition hover:bg-black disabled:cursor-not-allowed disabled:bg-ink/15 disabled:text-white">
            <SendHorizontal size={17} />
          </button>
        </div>
      </div>
    </section>
  )
}

function Composer({ draft, setDraft, onSubmit }) {
  const ref = useRef(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = Math.min(el.scrollHeight, 160) + 'px'
  }, [draft])
  return (
    <textarea
      ref={ref}
      rows={1}
      value={draft}
      onChange={(e) => setDraft(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); onSubmit() }
      }}
      placeholder="Ask about your tables and documents..."
      className="block max-h-40 min-h-9 min-w-0 flex-1 resize-none bg-transparent px-1 py-2 text-[14px] outline-none placeholder:text-ink/40"
    />
  )
}

function EmptyState({ hasFiles, onUploadClick, suggestions, onPick }) {
  if (!hasFiles) {
    return (
      <div className="mt-12 flex flex-col items-center px-4 text-center">
        <div className="grid h-14 w-14 place-items-center rounded-2xl border-2 border-ink bg-lime"><Upload size={24} /></div>
        <h2 className="mt-4 text-xl font-extrabold">Upload your files to get started</h2>
        <p className="mt-1.5 max-w-md text-sm text-ink/55">
          Add CSV tables and PDF, DOCX, TXT or MD documents, then ask questions across all of them. Every answer shows its sources.
        </p>
        <button onClick={onUploadClick} className="mt-5 rounded-xl bg-ink px-5 py-2.5 text-sm font-bold text-lime hover:bg-black">
          Choose files
        </button>
        <p className="mt-2 text-xs text-ink/40">or drop them anywhere on the page</p>
      </div>
    )
  }
  return (
    <div className="mt-12 flex flex-col items-center px-2 text-center">
      <BotAvatar size="h-12 w-12" />
      <h2 className="mt-4 text-xl font-extrabold">What would you like to know?</h2>
      <p className="mt-1.5 text-sm text-ink/55">Ask about your tables, your documents, or both together.</p>
      <div className="mt-6 grid w-full max-w-xl gap-2">
        {suggestions.map((s) => (
          <button key={s} onClick={() => onPick(s)}
            className="rounded-xl border border-line px-4 py-3 text-left text-[13.5px] font-semibold transition hover:border-ink hover:bg-lime-soft">
            {s}
          </button>
        ))}
      </div>
    </div>
  )
}
