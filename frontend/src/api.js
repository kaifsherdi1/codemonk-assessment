// Thin wrappers around the FastAPI backend. Vite proxies /api to http://localhost:8000.

async function json(res) {
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = body.detail || JSON.stringify(body)
    } catch { /* not json */ }
    throw new Error(detail)
  }
  return res.json()
}

const post = (url, body) =>
  fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}) })

export const api = {
  health: () => fetch('/api/health').then(json),
  listChats: () => fetch('/api/chats').then(json),
  createChat: () => post('/api/chats', {}).then(json),
  getChat: (id) => fetch(`/api/chats/${id}`).then(json),
  deleteChat: (id) => fetch(`/api/chats/${id}`, { method: 'DELETE' }).then(json),
  listFiles: () => fetch('/api/files').then(json),
  deleteFile: (id) => fetch(`/api/files/${id}`, { method: 'DELETE' }).then(json),
  uploadFiles: (files) => {
    const fd = new FormData()
    for (const f of files) fd.append('files', f)
    return fetch('/api/files', { method: 'POST', body: fd }).then(json)
  },
  exportUrl: (id) => `/api/chats/${id}/export`,
}

// POST a question and read the Server-Sent Events stream (EventSource only supports GET).
export async function streamMessage(chatId, content, webSearch, onEvent) {
  const res = await post(`/api/chats/${chatId}/messages`, { content, web_search: webSearch })
  if (!res.ok || !res.body) throw new Error(`Request failed (${res.status})`)
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const parts = buffer.split('\n\n')
    buffer = parts.pop()
    for (const part of parts) {
      const line = part.split('\n').find((l) => l.startsWith('data: '))
      if (line) onEvent(JSON.parse(line.slice(6)))
    }
  }
}
