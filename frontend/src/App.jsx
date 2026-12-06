import { useCallback, useEffect, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, Upload, X } from 'lucide-react'
import Sidebar from './components/Sidebar'
import ChatPanel from './components/ChatPanel'
import { api, streamMessage } from './api'

// Generic starter questions: they work for any uploaded files (nothing sample-specific).
const SUGGESTIONS = [
  'What tables are uploaded and how are they related?',
  'Summarize the latest version of each uploaded document.',
  'Which documents exist in more than one version, and what changed?',
]
const ACCEPT = '.csv,.pdf,.docx,.txt,.md'

export default function App() {
  const [health, setHealth] = useState(null)
  const [chats, setChats] = useState([])
  const [activeChatId, setActiveChatId] = useState(null)
  const [messages, setMessages] = useState([])
  const [files, setFiles] = useState([])
  const [uploading, setUploading] = useState(false)
  const [sending, setSending] = useState(false)
  const [status, setStatus] = useState('')
  const [webSearch, setWebSearch] = useState(false)
  const [draft, setDraft] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)       // sidebar drawer on small screens
  const [dragging, setDragging] = useState(false)
  const [toasts, setToasts] = useState([])
  const fileInput = useRef(null)

  const toast = useCallback((text, kind = 'info') => {
    const id = Math.random().toString(36).slice(2)
    setToasts((t) => [...t, { id, text, kind }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 5000)
  }, [])

  const refreshChats = useCallback(() => api.listChats().then(setChats).catch(() => {}), [])
  const refreshFiles = useCallback(() => api.listFiles().then(setFiles).catch(() => {}), [])

  const openChat = useCallback(async (id) => {
    setActiveChatId(id)
    setMenuOpen(false)
    try {
      const chat = await api.getChat(id)
      setMessages(chat.messages)
    } catch (e) {
      toast(`Could not open chat: ${e.message}`, 'error')
    }
  }, [toast])

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth({ status: 'down' }))
    refreshFiles()
    api.listChats().then((list) => {
      setChats(list)
      if (list.length) openChat(list[0].id)
    }).catch(() => toast('Backend is not reachable on http://localhost:8000', 'error'))
  }, [openChat, refreshFiles, toast])

  // ------------------------------------------------------------------ actions
  const newChat = async () => {
    const chat = await api.createChat()
    setActiveChatId(chat.id)
    setMessages([])
    setMenuOpen(false)
    refreshChats()
  }

  const deleteChat = async (id) => {
    await api.deleteChat(id)
    const rest = chats.filter((c) => c.id !== id)
    setChats(rest)
    if (id === activeChatId) {
      if (rest.length) openChat(rest[0].id)
      else { setActiveChatId(null); setMessages([]) }
    }
  }

  const upload = async (list) => {
    setUploading(true)
    try {
      const res = await api.uploadFiles(list)
      const ok = res.results.filter((r) => r.ok).length
      const failed = res.results.filter((r) => !r.ok)
      if (ok) toast(`${ok} file${ok > 1 ? 's' : ''} uploaded and indexed`, 'success')
      failed.forEach((f) => toast(f.error?.startsWith(f.filename) ? f.error : `${f.filename}: ${f.error}`, 'error'))
    } catch (e) {
      toast(`Upload failed: ${e.message}`, 'error')
    } finally {
      setUploading(false)
      refreshFiles()
    }
  }
  const openUpload = () => fileInput.current?.click()

  const deleteFile = async (id) => {
    await api.deleteFile(id)
    refreshFiles()
  }

  const canExport = Boolean(activeChatId && messages.length && !sending)
  const exportPdf = () => { if (canExport) window.location.href = api.exportUrl(activeChatId) }

  const send = async (text) => {
    let chatId = activeChatId
    if (!chatId) {
      const chat = await api.createChat()
      chatId = chat.id
      setActiveChatId(chatId)
    }
    const now = new Date().toISOString()
    setMessages((m) => [
      ...m,
      { id: 'tmp-user', role: 'user', content: text, created_at: now, web_search: webSearch },
      { id: 'pending', role: 'assistant', pending: true },
    ])
    setSending(true)
    setStatus('Thinking...')
    try {
      await streamMessage(chatId, text, webSearch, (ev) => {
        if (ev.type === 'user_message') {
          setMessages((m) => m.map((x) => (x.id === 'tmp-user' ? ev.message : x)))
        } else if (ev.type === 'status') {
          setStatus(ev.text)
        } else if (ev.type === 'done' || ev.type === 'error') {
          setMessages((m) => m.map((x) => (x.id === 'pending' ? ev.message : x)))
          if (ev.type === 'error') toast(ev.text, 'error')
        }
      })
    } catch (e) {
      toast(e.message, 'error')
      setMessages((m) => m.filter((x) => x.id !== 'pending'))
    } finally {
      setSending(false)
      setStatus('')
      refreshChats()
    }
  }

  // Drop files anywhere on the page to upload them.
  const dragProps = {
    onDragOver: (e) => { if (e.dataTransfer?.types?.includes('Files')) { e.preventDefault(); setDragging(true) } },
    onDragLeave: (e) => { if (e.currentTarget === e.target) setDragging(false) },
    onDrop: (e) => {
      e.preventDefault()
      setDragging(false)
      if (e.dataTransfer.files?.length) upload([...e.dataTransfer.files])
    },
  }

  return (
    <div className="flex h-full" {...dragProps}>
      <Sidebar
        open={menuOpen}
        onClose={() => setMenuOpen(false)}
        chats={chats}
        activeChatId={activeChatId}
        onSelectChat={openChat}
        onNewChat={newChat}
        onDeleteChat={deleteChat}
        files={files}
        uploading={uploading}
        onUploadClick={openUpload}
        onDeleteFile={deleteFile}
      />

      <ChatPanel
        chat={chats.find((c) => c.id === activeChatId)}
        messages={messages}
        status={status}
        health={health}
        sending={sending}
        draft={draft}
        setDraft={setDraft}
        onSend={send}
        webSearch={webSearch}
        onToggleWeb={() => setWebSearch((w) => !w)}
        onUploadClick={openUpload}
        onExport={exportPdf}
        canExport={canExport}
        onOpenMenu={() => setMenuOpen(true)}
        hasFiles={files.length > 0}
        suggestions={SUGGESTIONS}
      />

      <input ref={fileInput} type="file" multiple accept={ACCEPT} className="hidden"
        onChange={(e) => { if (e.target.files?.length) upload([...e.target.files]); e.target.value = '' }} />

      {/* Drag-and-drop overlay */}
      {dragging && (
        <div className="pointer-events-none fixed inset-0 z-50 grid place-items-center bg-ink/55">
          <div className="flex flex-col items-center gap-2 rounded-3xl border-2 border-dashed border-lime px-12 py-10 text-lime">
            <Upload size={36} />
            <div className="text-lg font-extrabold">Drop files to upload</div>
            <div className="text-sm text-white/80">CSV, PDF, DOCX, TXT or MD</div>
          </div>
        </div>
      )}

      {/* Toasts */}
      <div className="pointer-events-none fixed right-3 bottom-24 z-50 flex w-[min(24rem,calc(100vw-1.5rem))] flex-col gap-2 sm:right-6">
        {toasts.map((t) => (
          <div key={t.id} className={`pointer-events-auto flex items-start gap-2.5 rounded-xl bg-white px-4 py-3 text-sm shadow-xl ring-1 ${
            t.kind === 'error' ? 'ring-rose-200' : 'ring-emerald-200'}`}>
            {t.kind === 'error'
              ? <AlertTriangle size={17} className="mt-0.5 shrink-0 text-rose-500" />
              : <CheckCircle2 size={17} className="mt-0.5 shrink-0 text-emerald-500" />}
            <span className="flex-1 font-semibold">{t.text}</span>
            <button onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))} className="text-ink/40 hover:text-ink" aria-label="Dismiss"><X size={15} /></button>
          </div>
        ))}
      </div>
    </div>
  )
}
