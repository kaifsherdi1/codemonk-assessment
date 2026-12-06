import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Globe, User, Zap } from 'lucide-react'
import ChartView from './ChartView'
import Sources from './Sources'
import { dayTime, linkCitations } from '../utils'

const BADGE = {
  T: 'bg-lime text-ink hover:bg-lime-strong',
  D: 'bg-ink text-lime hover:bg-black',
  W: 'border border-ink bg-white text-ink hover:bg-canvas',
}

function jumpTo(messageId, citeId) {
  const el = document.getElementById(`src-${messageId}-${citeId}`)
  if (!el) return
  el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  el.classList.remove('cite-flash')
  void el.offsetWidth
  el.classList.add('cite-flash')
}

export function BotAvatar({ size = 'h-10 w-10', className = '' }) {
  return (
    <div className={`${className || 'grid'} ${size} shrink-0 place-items-center rounded-xl border-2 border-ink bg-lime text-ink shadow-sm`}>
      <Zap size={20} fill="currentColor" />
    </div>
  )
}

function UserAvatar() {
  return (
    <div className="hidden h-10 w-10 shrink-0 place-items-center rounded-xl bg-ink text-white shadow-sm sm:grid">
      <User size={20} />
    </div>
  )
}

export default function Message({ message, status }) {
  // ---- user: yellow bubble on the right
  if (message.role === 'user') {
    return (
      <div className="flex items-end justify-end gap-3">
        <div className="flex max-w-[88%] flex-col items-end sm:max-w-[72%]">
          <div className="bubble-out rounded-2xl bg-lime px-4 py-3 text-[14px] leading-relaxed whitespace-pre-wrap text-ink">
            {message.content}
          </div>
          <div className="mt-1.5 flex items-center gap-2 text-[11px] text-ink/45">
            {message.web_search && (
              <span className="flex items-center gap-1 rounded-full bg-ink px-2 py-px font-semibold text-lime"><Globe size={10} /> web on</span>
            )}
            {dayTime(message.created_at)}
          </div>
        </div>
        <UserAvatar />
      </div>
    )
  }

  // ---- assistant still working: typing bubble
  if (message.pending) {
    return (
      <div className="flex items-end gap-3">
        <BotAvatar className="hidden sm:grid" />
        <div className="flex flex-col">
          <div className="bubble-in flex items-center gap-1.5 rounded-2xl bg-bubble px-5 py-4">
            <span className="typing-dot h-2 w-2 rounded-full bg-ink/60" />
            <span className="typing-dot h-2 w-2 rounded-full bg-ink/60" />
            <span className="typing-dot h-2 w-2 rounded-full bg-ink/60" />
          </div>
          <div className="mt-1.5 text-[11px] font-semibold text-ink/45">{status || 'Typing...'}</div>
        </div>
      </div>
    )
  }

  // ---- assistant answer: light grey bubble on the left
  return (
    <div className="flex items-end gap-3">
      <BotAvatar className="hidden sm:grid" />
      <div className="flex min-w-0 max-w-full flex-col sm:max-w-[85%]">
        <div className="bubble-in rounded-2xl bg-bubble px-4 py-3.5 sm:px-5 sm:py-4">
          <div className="answer prose prose-sm max-w-none text-[14px] text-ink prose-headings:text-ink prose-strong:text-ink prose-code:before:content-none prose-code:after:content-none">
            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              components={{
                // wide tables scroll sideways instead of breaking the layout on small screens
                table: ({ children }) => <div className="scroll-thin overflow-x-auto"><table>{children}</table></div>,
                // Charts are drawn by the app; an image link written by the model would be broken.
                img: () => null,
                a: ({ href, children }) => {
                  if (href?.startsWith('#cite-')) {
                    const id = href.slice(6)
                    return (
                      <button
                        onClick={() => jumpTo(message.id, id)}
                        className={`mx-0.5 inline-flex -translate-y-0.5 items-center rounded-md px-1.5 py-px align-baseline font-mono text-[10.5px] font-semibold no-underline transition ${BADGE[id[0]] || BADGE.T}`}
                      >
                        {id}
                      </button>
                    )
                  }
                  return <a href={href} target="_blank" rel="noreferrer">{children}</a>
                },
              }}
            >
              {linkCitations(message.content)}
            </ReactMarkdown>
          </div>
          {message.chart && <ChartView chart={message.chart} />}
          <Sources citations={message.citations} messageId={message.id} />
        </div>
        <div className="mt-1.5 self-end text-[11px] text-ink/45">{dayTime(message.created_at)}</div>
      </div>
    </div>
  )
}
