"""SQLite storage for chats, messages and uploaded-file metadata.

Everything the app must remember across a backend restart lives here
(the tables themselves live in DuckDB, document chunks in Chroma).
"""
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime

from .config import SQLITE_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    role TEXT NOT NULL,                 -- 'user' | 'assistant'
    content TEXT NOT NULL,              -- markdown
    citations TEXT NOT NULL DEFAULT '[]',
    chart TEXT,                         -- JSON chart spec or NULL
    web_search INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, created_at);
CREATE TABLE IF NOT EXISTS files (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    kind TEXT NOT NULL,                 -- 'table' | 'document'
    stored_path TEXT NOT NULL,
    table_name TEXT,
    row_count INTEGER,
    doc_title TEXT,
    doc_family TEXT,
    family_keys TEXT,                   -- JSON list of normalised keys
    doc_date TEXT,                      -- ISO date or NULL
    doc_version TEXT,
    chunk_count INTEGER,
    uploaded_at TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def new_id() -> str:
    return uuid.uuid4().hex[:12]


@contextmanager
def connect():
    conn = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as c:
        c.executescript(SCHEMA)


# ---------------------------------------------------------------- chats
def create_chat(title: str = "New chat") -> dict:
    ts = now_iso()
    chat = {"id": new_id(), "title": title, "created_at": ts, "updated_at": ts}
    with connect() as c:
        c.execute("INSERT INTO chats VALUES (:id, :title, :created_at, :updated_at)", chat)
    return chat


def list_chats() -> list[dict]:
    """Chats, newest first, with the last message as a preview for the chat list."""
    with connect() as c:
        rows = c.execute(
            "SELECT c.*, "
            "  (SELECT m.content FROM messages m WHERE m.chat_id = c.id "
            "   ORDER BY m.created_at DESC, m.rowid DESC LIMIT 1) AS last_message, "
            "  (SELECT COUNT(*) FROM messages m WHERE m.chat_id = c.id) AS message_count "
            "FROM chats c ORDER BY c.updated_at DESC").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["last_message"] = (d.get("last_message") or "")[:200]
        out.append(d)
    return out


def get_chat(chat_id: str) -> dict | None:
    with connect() as c:
        r = c.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
    return dict(r) if r else None


def rename_chat(chat_id: str, title: str) -> None:
    with connect() as c:
        c.execute("UPDATE chats SET title = ? WHERE id = ?", (title, chat_id))


def touch_chat(chat_id: str) -> None:
    with connect() as c:
        c.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now_iso(), chat_id))


def delete_chat(chat_id: str) -> None:
    with connect() as c:
        c.execute("DELETE FROM chats WHERE id = ?", (chat_id,))


# ------------------------------------------------------------- messages
def _message_row(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["citations"] = json.loads(d.get("citations") or "[]")
    d["chart"] = json.loads(d["chart"]) if d.get("chart") else None
    d["web_search"] = bool(d.get("web_search"))
    return d


def add_message(chat_id: str, role: str, content: str, citations=None, chart=None,
                web_search: bool = False) -> dict:
    msg = {
        "id": new_id(), "chat_id": chat_id, "role": role, "content": content,
        "citations": json.dumps(citations or []),
        "chart": json.dumps(chart) if chart else None,
        "web_search": int(bool(web_search)), "created_at": now_iso(),
    }
    with connect() as c:
        c.execute(
            "INSERT INTO messages VALUES (:id, :chat_id, :role, :content, :citations, :chart, "
            ":web_search, :created_at)", msg)
        c.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (msg["created_at"], chat_id))
    msg["citations"] = citations or []
    msg["chart"] = chart
    msg["web_search"] = bool(web_search)
    return msg


def list_messages(chat_id: str) -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT * FROM messages WHERE chat_id = ? ORDER BY created_at, rowid", (chat_id,)
        ).fetchall()
    return [_message_row(r) for r in rows]


# ---------------------------------------------------------------- files
FILE_COLUMNS = ("id", "filename", "kind", "stored_path", "table_name", "row_count", "doc_title",
                "doc_family", "family_keys", "doc_date", "doc_version", "chunk_count",
                "uploaded_at")


def add_file(**fields) -> dict:
    row = {k: fields.get(k) for k in FILE_COLUMNS}
    row["id"] = row["id"] or new_id()
    row["uploaded_at"] = row["uploaded_at"] or now_iso()
    if isinstance(row["family_keys"], (list, set, tuple)):
        row["family_keys"] = json.dumps(sorted(row["family_keys"]))
    with connect() as c:
        c.execute(f"INSERT INTO files ({', '.join(FILE_COLUMNS)}) VALUES "
                  f"({', '.join(':' + k for k in FILE_COLUMNS)})", row)
    return row


def list_files(kind: str | None = None) -> list[dict]:
    with connect() as c:
        if kind:
            rows = c.execute("SELECT * FROM files WHERE kind = ? ORDER BY uploaded_at", (kind,))
        else:
            rows = c.execute("SELECT * FROM files ORDER BY kind DESC, filename")
        return [dict(r) for r in rows.fetchall()]


def get_file(file_id: str) -> dict | None:
    with connect() as c:
        r = c.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    return dict(r) if r else None


def find_file_by_name(filename: str) -> dict | None:
    with connect() as c:
        r = c.execute("SELECT * FROM files WHERE filename = ?", (filename,)).fetchone()
    return dict(r) if r else None


def delete_file(file_id: str) -> None:
    with connect() as c:
        c.execute("DELETE FROM files WHERE id = ?", (file_id,))
