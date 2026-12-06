import { useState } from 'react'
import { ChevronDown, ChevronUp, FileText, Loader2, Plus, Search, Sheet, Trash2, Upload, X, Zap } from 'lucide-react'
import { plainPreview, relativeTime } from '../utils'

// Left sidebar: brand, New chat, chat history, uploaded files.
// On small screens it is a slide-in drawer (open/onClose); on large screens it is always visible.
export default function Sidebar({
  open, onClose, chats, activeChatId, onSelectChat, onNewChat, onDeleteChat,
  files, uploading, onUploadClick, onDeleteFile,
}) {
  const [query, setQuery] = useState('')
  const q = query.trim().toLowerCase()
  const shown = q ? chats.filter((c) => `${c.title} ${c.last_message || ''}`.toLowerCase().includes(q)) : chats

  return (
    <>
      {/* backdrop (mobile only) */}
      {open && <div onClick={onClose} className="fixed inset-0 z-30 bg-ink/40 lg:hidden" />}

      <aside className={`fixed inset-y-0 left-0 z-40 flex w-[290px] flex-col border-r border-line bg-panel transition-transform duration-200
        lg:static lg:z-auto lg:translate-x-0 ${open ? 'translate-x-0' : '-translate-x-full'}`}>

        {/* Brand */}
        <div className="flex items-center gap-2.5 px-4 pt-4 pb-3">
          <div className="grid h-9 w-9 place-items-center rounded-xl border-2 border-ink bg-lime text-ink">
            <Zap size={18} fill="currentColor" />
          </div>
          <div className="flex-1 text-[17px] font-extrabold tracking-tight">VoltKart Assist</div>
          <button onClick={onClose} className="rounded-lg p-1.5 text-ink/60 hover:bg-ink/5 lg:hidden" aria-label="Close menu">
            <X size={18} />
          </button>
        </div>

        {/* New chat + search */}
        <div className="space-y-2.5 px-4">
          <button
            onClick={onNewChat}
            className="flex w-full items-center justify-center gap-2 rounded-xl border-2 border-ink bg-lime py-2.5 text-sm font-extrabold text-ink shadow-[2px_2px_0_#111] transition hover:bg-lime-strong"
          >
            <Plus size={17} strokeWidth={2.6} /> New chat
          </button>
          <label className="flex items-center gap-2 rounded-xl border border-line bg-white px-3 py-2 text-[13px] focus-within:border-ink/40">
            <Search size={15} className="text-ink/45" />
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search chats"
              className="w-full bg-transparent outline-none placeholder:text-ink/40" />
          </label>
        </div>

        {/* Chats */}
        <div className="mt-4 px-5 text-[11px] font-extrabold uppercase tracking-wider text-ink/45">Chats</div>
        <div className="scroll-thin mt-1.5 min-h-0 flex-1 space-y-1 overflow-y-auto px-2.5 pb-3">
          {shown.length === 0 && (
            <div className="px-3 py-4 text-sm text-ink/45">{q ? 'No chats match your search' : 'No chats yet'}</div>
          )}
          {shown.map((c) => {
            const active = c.id === activeChatId
            return (
              <div key={c.id} onClick={() => onSelectChat(c.id)}
                className={`group flex cursor-pointer items-start gap-2 rounded-xl px-3 py-2.5 transition
                  ${active ? 'bg-white ring-2 ring-ink' : 'hover:bg-white'}`}>
                <div className="min-w-0 flex-1">
                  <div className="flex items-baseline gap-2">
                    <div className="flex-1 truncate text-[13.5px] font-bold">{c.title}</div>
                    <div className="shrink-0 text-[10.5px] text-ink/40">{relativeTime(c.updated_at)}</div>
                  </div>
                  <div className="truncate text-[12px] text-ink/50">{plainPreview(c.last_message) || 'No messages yet'}</div>
                </div>
                <button title="Delete chat" aria-label="Delete chat"
                  onClick={(e) => { e.stopPropagation(); if (confirm(`Delete chat "${c.title}"?`)) onDeleteChat(c.id) }}
                  className="mt-0.5 rounded p-1 text-ink/35 transition hover:text-rose-600 lg:opacity-0 lg:group-hover:opacity-100">
                  <Trash2 size={13} />
                </button>
              </div>
            )
          })}
        </div>

        <FilesSection files={files} uploading={uploading} onUploadClick={onUploadClick} onDeleteFile={onDeleteFile} />
      </aside>
    </>
  )
}

function FilesSection({ files, uploading, onUploadClick, onDeleteFile }) {
  const [open, setOpen] = useState(false)
  const tables = files.filter((f) => f.kind === 'table')
  const docs = files.filter((f) => f.kind === 'document')

  return (
    <div className="border-t border-line bg-white">
      <div className="flex items-center gap-2 px-4 py-3">
        <button onClick={() => setOpen(!open)} className="flex flex-1 items-center gap-2 text-left text-[13px] font-extrabold">
          Files
          <span className="rounded-full bg-ink px-2 py-px text-[10.5px] text-lime">{files.length}</span>
          <span className="text-[11px] font-semibold text-ink/45">{tables.length} tables · {docs.length} docs</span>
          {open ? <ChevronDown size={15} className="ml-auto" /> : <ChevronUp size={15} className="ml-auto" />}
        </button>
        <button onClick={onUploadClick} disabled={uploading} title="Upload files"
          className="grid h-8 w-8 place-items-center rounded-lg border border-ink/20 hover:bg-lime disabled:opacity-60">
          {uploading ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />}
        </button>
      </div>

      {open && (
        <div className="scroll-thin max-h-72 space-y-3 overflow-y-auto px-3 pb-3">
          {files.length === 0 && <div className="px-1 text-xs text-ink/45">No files yet. Upload CSV, PDF, DOCX, TXT or MD.</div>}
          {tables.length > 0 && (
            <FileGroup title="Tables">
              {tables.map((f) => (
                <FileRow key={f.id} file={f} icon={Sheet} onDelete={onDeleteFile}
                  meta={`${f.row_count?.toLocaleString()} rows · ${f.table_name}`} />
              ))}
            </FileGroup>
          )}
          {docs.length > 0 && (
            <FileGroup title="Documents">
              {docs.map((f) => (
                <FileRow key={f.id} file={f} icon={FileText} onDelete={onDeleteFile}
                  meta={<>{f.doc_date || 'undated'} · {f.is_latest
                    ? <span className="rounded bg-lime px-1 font-bold">latest</span>
                    : <span className="text-ink/45">older version</span>}</>} />
              ))}
            </FileGroup>
          )}
        </div>
      )}
    </div>
  )
}

function FileGroup({ title, children }) {
  return (
    <div>
      <div className="px-1 pb-1 text-[10.5px] font-extrabold uppercase tracking-wider text-ink/40">{title}</div>
      <div className="space-y-1">{children}</div>
    </div>
  )
}

function FileRow({ file, icon: Icon, meta, onDelete }) {
  return (
    <div className="group flex items-center gap-2 rounded-lg px-1.5 py-1 hover:bg-canvas" title={file.doc_title || file.filename}>
      <Icon size={15} className="shrink-0 text-ink/60" />
      <div className="min-w-0 flex-1">
        <div className="truncate text-[12px] font-bold">{file.filename}</div>
        <div className="truncate text-[10.5px] text-ink/50">{meta}</div>
      </div>
      <button onClick={() => { if (confirm(`Remove ${file.filename}?`)) onDelete(file.id) }} title="Remove file" aria-label="Remove file"
        className="rounded p-1 text-ink/35 transition hover:text-rose-600 lg:opacity-0 lg:group-hover:opacity-100">
        <Trash2 size={13} />
      </button>
    </div>
  )
}
