export function formatTime(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  return d.toLocaleString(undefined, { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

// "Today 4:30 PM", "Yesterday 9:05 AM" or "03 Dec, 4:30 PM" (shown under each bubble).
export function dayTime(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  const time = d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
  const today = new Date()
  const yesterday = new Date(Date.now() - 86400000)
  if (d.toDateString() === today.toDateString()) return `Today ${time}`
  if (d.toDateString() === yesterday.toDateString()) return `Yesterday ${time}`
  return `${d.toLocaleDateString(undefined, { day: '2-digit', month: 'short' })}, ${time}`
}

export function longDate(d = new Date()) {
  return new Date(d).toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' })
}

export function relativeTime(iso) {
  if (!iso) return ''
  const diff = (Date.now() - new Date(iso).getTime()) / 1000
  if (diff < 60) return 'now'
  if (diff < 3600) return `${Math.floor(diff / 60)}m`
  if (diff < 86400) return `${Math.floor(diff / 3600)}h`
  return new Date(iso).toLocaleDateString(undefined, { day: '2-digit', month: 'short' })
}

// Plain one-line preview of a markdown message for the chat list.
export function plainPreview(md) {
  return (md || '')
    .replace(/\[(?:[TDW]\d+(?:\s*[,;]\s*)?)+\]/g, '')
    .replace(/[#*_`>|]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}

export function formatNumber(v) {
  if (typeof v !== 'number') return v
  return v.toLocaleString('en-IN', { maximumFractionDigits: 2 })
}

export function compactNumber(v) {
  if (typeof v !== 'number') return v
  return new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 }).format(v)
}

// Turn "[T1]" / "[T1, D2]" / "[T1][D2]" markers into markdown links the renderer shows as badges.
export function linkCitations(text) {
  return (text || '').replace(/\[((?:[TDW]\d+)(?:\s*[,;]\s*[TDW]\d+)*)\]/g, (_, ids) =>
    ids
      .split(/\s*[,;]\s*/)
      .map((id) => `[${id}](#cite-${id})`)
      .join(''),
  )
}
