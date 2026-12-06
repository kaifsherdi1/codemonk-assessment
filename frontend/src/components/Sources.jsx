import { useState } from 'react'
import { ChevronDown, ChevronRight, Database, ExternalLink, FileText, Globe } from 'lucide-react'
import { formatNumber } from '../utils'

// Citations under an answer: documents (file, date, page/section), tables (tables + viewable SQL), web (title + URL).
export default function Sources({ citations, messageId }) {
  const [open, setOpen] = useState(true)
  if (!citations?.length) return null
  return (
    <div className="mt-3 rounded-xl border border-line bg-white/70">
      <button
        onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-1.5 px-3 py-2 text-[11px] font-extrabold uppercase tracking-wider text-ink/55"
      >
        {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        Sources ({citations.length})
      </button>
      {open && (
        <div className="space-y-2 px-2.5 pb-2.5">
          {citations.map((c) => (
            <div key={c.id} id={`src-${messageId}-${c.id}`} className="rounded-lg bg-white p-2.5 text-[12.5px] border border-line">
              {c.type === 'document' && <DocSource c={c} />}
              {c.type === 'table' && <TableSource c={c} />}
              {c.type === 'web' && <WebSource c={c} />}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function Badge({ id, color }) {
  return <span className={`mr-1.5 rounded-md px-1.5 py-0.5 font-mono text-[11px] font-semibold ${color}`}>{id}</span>
}

function DocSource({ c }) {
  const where = [c.page ? `page ${c.page}` : null, c.section ? `section "${c.section}"` : null].filter(Boolean).join(' · ')
  return (
    <div>
      <div className="flex flex-wrap items-center gap-y-1">
        <Badge id={c.id} color="bg-ink text-lime" />
        <FileText size={14} className="mr-1 text-ink" />
        <span className="font-bold text-ink">{c.filename}</span>
        <span className="ml-2 rounded-full bg-canvas px-2 py-0.5 text-[11px] text-ink/70">dated {c.doc_date || 'unknown'}</span>
        {c.is_latest ? (
          <span className="ml-1.5 rounded-full bg-lime px-2 py-0.5 text-[11px] font-bold text-ink">latest version</span>
        ) : (
          <span className="ml-1.5 rounded-full bg-ink/10 px-2 py-0.5 text-[11px] font-bold text-ink/70">older version</span>
        )}
      </div>
      {where && <div className="mt-1 text-xs text-ink/55">{where}</div>}
      {c.snippet && <blockquote className="mt-1.5 line-clamp-3 border-l-2 border-lime-strong pl-2 text-xs italic text-ink/65">{c.snippet}</blockquote>}
    </div>
  )
}

function TableSource({ c }) {
  const [show, setShow] = useState(false)
  const cols = c.columns || (c.preview?.[0] ? Object.keys(c.preview[0]) : [])
  return (
    <div>
      <div className="flex flex-wrap items-center gap-y-1">
        <Badge id={c.id} color="bg-lime text-ink" />
        <Database size={14} className="mr-1 text-ink" />
        <span className="font-bold text-ink">Tables: {(c.tables || []).join(', ') || '—'}</span>
        <span className="ml-2 text-xs text-ink/55">{c.row_count} result row{c.row_count === 1 ? '' : 's'}</span>
        <button onClick={() => setShow(!show)} className="ml-auto rounded-full bg-ink px-2.5 py-0.5 text-xs font-bold text-lime hover:bg-black">
          {show ? 'Hide SQL' : 'View SQL'}
        </button>
      </div>
      {show && (
        <div className="mt-2 space-y-2">
          <pre className="scroll-thin overflow-x-auto rounded-lg bg-ink p-3 font-mono text-[12px] leading-relaxed text-lime-soft">{c.sql}</pre>
          {c.preview?.length > 0 && (
            <div className="scroll-thin overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr>{cols.map((k) => <th key={k} className="border border-line bg-canvas px-2 py-1 text-left">{k}</th>)}</tr>
                </thead>
                <tbody>
                  {c.preview.map((row, i) => (
                    <tr key={i}>{cols.map((k) => <td key={k} className="border border-line px-2 py-1">{formatNumber(row[k])}</td>)}</tr>
                  ))}
                </tbody>
              </table>
              {c.row_count > c.preview.length && (
                <div className="mt-1 text-[11px] text-ink/45">Showing first {c.preview.length} of {c.row_count} rows</div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function WebSource({ c }) {
  return (
    <div className="flex flex-wrap items-center gap-y-1">
      <Badge id={c.id} color="border border-ink bg-white text-ink" />
      <Globe size={14} className="mr-1 text-ink" />
      <a href={c.url} target="_blank" rel="noopener noreferrer" className="font-bold text-ink hover:underline">
        {c.title || c.url}
      </a>
      <ExternalLink size={12} className="ml-1 text-ink/40" />
      <div className="w-full truncate text-xs text-ink/55">{c.url}</div>
    </div>
  )
}
