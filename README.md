# VoltKart Multi-Source Chat Assistant

A full-stack chat assistant that answers questions from **uploaded CSV tables**, **uploaded dated
documents** (PDF / DOCX / TXT / MD) and, optionally, **the web**, with a **citation on every fact**.

- **Frontend:** React (Vite) + Tailwind CSS + react-markdown + Recharts
- **Backend:** Python 3.12 + FastAPI
- **AI layer:** LangGraph tool-calling agent (LangChain core), Gemini or Groq as LLM
- **Storage:** SQLite (chats, messages, citations, file metadata) · DuckDB (tables) · Chroma (document chunks). All are stored on disk, so they survive a backend restart.

> Demo video: _add link here_ · Evaluation exports: [`evaluation/`](evaluation/)

---

## Features

| # | Requirement | Status |
|---|---|---|
| 1 | Chat interface with formatted markdown answers (tables, code) | ✅ Core |
| 2 | Upload CSV / PDF / DOCX / TXT (and MD), listed in the UI, more files can be added at any time | ✅ Core |
| 3 | Questions that need joins across 2+ tables, with exact numbers | ✅ Core |
| 4 | Dated documents: conflicting versions resolved by the most recent document date; facts only found in older versions are flagged | ✅ Core |
| 5 | Citations on every answer: file, date, page/section for documents; tables + viewable SQL for table facts; honest "not found" | ✅ Core |
| 6 | Conversation memory with follow-ups, persisted across backend restarts | ✅ Core |
| 7 | Export a chat as PDF (timestamps, citations, charts, web-search state per message) | ✅ Core |
| 8 | Web search toggle per message (Tavily), with title + URL citations | ✅ Bonus |
| 9 | Multiple chats: create, list, switch, continue, delete; no context leaks between chats | ✅ Bonus |
| 10 | Inline bar / line / pie charts from SQL, with title, axis labels and a citation | ✅ Bonus |

---

## Architecture

```mermaid
flowchart TD
    UI["React UI<br/>chat · upload · sources · charts · export"]
    API["FastAPI<br/>/api/files · /api/chats · /api/chats/:id/messages (SSE) · /export"]
    ING["Ingestion<br/>CSV → DuckDB<br/>PDF/DOCX/TXT → title, date, version, family, sections"]
    AG["LangGraph agent<br/>agent node ⇄ tools node"]
    LLM["LLM<br/>Gemini / Groq"]
    SQLITE[("SQLite<br/>chats · messages · citations · files")]
    DUCK[("DuckDB<br/>uploaded tables")]
    CHROMA[("Chroma<br/>document chunks + metadata<br/>FastEmbed embeddings")]
    WEB["Tavily web search<br/>(only when toggle is ON)"]
    PDF["PDF export<br/>markdown → xhtml2pdf<br/>charts via matplotlib"]

    UI -- upload --> API --> ING
    ING --> DUCK
    ING --> CHROMA
    UI -- question + web toggle --> API
    API <--> SQLITE
    API --> AG
    AG <--> LLM
    AG -- run_sql / make_chart --> DUCK
    AG -- search_documents --> CHROMA
    AG -- web_search --> WEB
    AG -- answer + citations + chart --> API -- SSE events --> UI
    UI -- Export PDF --> API --> PDF
```

### How a question flows

1. The UI posts the question (and the web-search toggle) to `POST /api/chats/{id}/messages`.
   The user message is saved to SQLite immediately.
2. The backend loads **this chat's** earlier messages from SQLite (memory), and builds a fresh
   system prompt from what is uploaded right now: table schemas, detected join keys, low-cardinality
   values, table documentation (e.g. a data dictionary) and the list of documents with dates/versions.
3. The LangGraph agent loops: the LLM decides which tools to call (`run_sql`, `search_documents`,
   `make_chart`, and `web_search` only if the toggle is ON). Every tool registers a citation
   (`T1`, `D3`, `W1`...) and returns its result with that id.
4. The LLM writes the answer with citation markers after each fact. The backend keeps the
   citations actually referenced and saves answer + citations + chart to SQLite.
5. Progress (`Running SQL…`, `Searching the documents…`) is streamed to the UI with Server-Sent
   Events; the final answer arrives as one `done` event and is rendered with clickable citation
   badges and a Sources panel.

---

## Setup (fresh machine)

**Prerequisites:** Python 3.12, Node.js 18+ (tested with Node 24), Git.
**Keys:** a free Gemini key from <https://aistudio.google.com> *or* a free Groq key from
<https://console.groq.com>. Optional: a free Tavily key from <https://tavily.com> for web search.

### Windows (PowerShell)

```powershell
git clone <this-repo-url> voltkart-chat
cd voltkart-chat
.\setup.ps1                 # venv + pip install + npm install + creates backend\.env
notepad backend\.env        # add GOOGLE_API_KEY (and TAVILY_API_KEY for web search)
.\start-backend.ps1         # terminal 1  -> http://localhost:8000
.\start-frontend.ps1        # terminal 2  -> http://localhost:5173
```

If PowerShell blocks scripts: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

### macOS / Linux

```bash
git clone <this-repo-url> voltkart-chat && cd voltkart-chat
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-lock.txt      # exact tested versions (or: requirements.txt)
cp .env.example .env                      # then add your key(s)
uvicorn app.main:app --port 8000          # terminal 1
cd ../frontend && npm install && npm run dev   # terminal 2 -> http://localhost:5173
```

Open <http://localhost:5173>, upload the files (drop them anywhere on the page, or use "Upload"), and ask.
The assignment's sample bundle is included in `sample_data/VoltKart_Sample_Bundle/`: upload all
files from its `tables/` and `documents/` folders plus `DATA_DICTIONARY.md`.
The first upload downloads the small local embedding model (~70 MB, once).

**Single-server option:** `cd frontend && npm run build`, then the backend also serves the UI at
<http://localhost:8000>.

**Switching LLM:** set `LLM_PROVIDER=groq` and `GROQ_API_KEY` in `backend/.env`. Model names are
in `.env` (`GEMINI_MODEL`, `GROQ_MODEL`); providers retire models over time, so use a current
name from the provider console if you get a "model not found" error.

**Free-tier limits and backups:** `GEMINI_MODEL` and `GROQ_MODEL` may list several models, comma
separated. The app tries the `LLM_PROVIDER` models first, then the other provider's models (if its
key is set). A model that returns a rate-limit / quota error, is overloaded, or does not answer within
120 s is skipped for a while (1 h for a used-up daily quota) and the next one answers. If all are
used up, the chat shows a short message with the waiting time. Free tiers are small (for example
about 20 requests per day per Gemini model, and 8K tokens per minute on Groq's free tier), and one
answer takes 2-4 model calls. Questions that search many documents can be too large for Groq's free
per-minute limit, so Gemini is the main model and Groq is a backup.
As a guard against made-up answers, an answer that cites a source id no tool returned is sent back
to the model once to redo it with the tools; if it still happens, no answer is shown.

### Environment variables (`backend/.env.example`)

| Variable | Purpose |
|---|---|
| `LLM_PROVIDER` | `gemini` (default) or `groq` |
| `GOOGLE_API_KEY`, `GEMINI_MODEL` | Gemini key and model(s), comma separated in order of preference |
| `GEMINI_THINKING_LEVEL` | Gemini 3+ thinking level: `minimal`, `low` (default, fast), `medium`, `high` or `default` |
| `GEMINI_THINKING_BUDGET` | Gemini 2.x thinking tokens per call (default 1024; -1 = model default) |
| `GROQ_API_KEY`, `GROQ_MODEL` | Groq key and model(s), comma separated |
| `EMBEDDING_MODEL` | Local FastEmbed model (default `BAAI/bge-small-en-v1.5`) |
| `TAVILY_API_KEY` | Web search (optional; toggle does nothing useful without it) |
| `DATA_DIR` | Where SQLite, DuckDB, Chroma and uploads are stored (default `backend/data`) |
| `FRONTEND_ORIGIN` | CORS origin of the dev server |
| `HISTORY_MESSAGES`, `MAX_AGENT_STEPS` | Memory window and agent step limit |

To start from an empty app, stop the backend and delete `backend/data/`.

---

## How each requirement is met

### 1-2. Chat UI and file upload
- `frontend/src/App.jsx`, `components/*`: chat window, sidebar with chats and files (a slide-in drawer on phones), drag & drop anywhere.
- `POST /api/files` (`backend/app/routers/files.py`) accepts several files at once; each file is
  ingested independently and errors are reported per file. Uploading a file with the same name
  replaces the previous one. Files are shared by all chats (one workspace).

### 3. Questions over related tables: exact numbers
- `backend/app/ingest/tables.py`: each CSV becomes a DuckDB table (types inferred).
- The system prompt contains, for every table: columns + types, row count, sample rows, the distinct
  values of low-cardinality text columns (so filters use exact values like `'Laptops'`), date ranges,
  and **join keys detected from shared column names**, with direction from uniqueness
  (e.g. `orders.store_id -> stores.store_id`).
- The LLM never does arithmetic: it must call `run_sql`, and DuckDB computes the result.
  `run_sql` only accepts a single `SELECT`/`WITH` query and blocks write statements and file-reading
  functions.
- **Business definitions are not hard-coded.** Any uploaded document that mentions several of the
  tables' column names (e.g. `DATA_DICTIONARY.md`) is detected as *table documentation* and put in the
  prompt, so rules like "revenue = delivered orders only" come from the data owner's document.

### 4. Dated documents and versions
- `backend/app/ingest/documents.py`
  - Text extraction: PDF with `pypdf` (keeps **page numbers**), DOCX with `python-docx` (heading styles,
    list items), TXT/MD (underlined / numbered / markdown headings). Chunks are **sections**.
  - **Document date:** "Document Date", "Effective Date", "Issued", "Last updated", etc. in the body;
    falls back to a date in the file name. ISO dates are never parsed day-first.
  - **Family** (which files are versions of the same document): normalised title **or** file name
    with dates/version tokens removed. `VOLTKART RETURN & REFUND POLICY` (TXT) and
    `VoltKart Return & Refund Policy` (PDF/DOCX) end up in one family.
- `search_documents` is **version-aware**: it finds matching families (embeddings + keyword fallback)
  and then returns passages from **every version** of each family, newest first, labelled
  `LATEST VERSION` / `OLDER VERSION (superseded by …)`. Short documents are returned whole, so the
  model can see both *what* the latest version says and *that it is silent* on a topic.
- Prompt rules: conflicting values → use the latest version; a fact found only in an older version →
  answer but state the file and date it came from and that the latest version does not mention it.

### 5. Citations
- `backend/app/agent/context.py`: every tool result registers a structured citation:
  - document: file name, document date, version, page, section, snippet, latest/older
  - table: tables used, **the exact SQL**, row count, preview rows
  - web: title, URL
- The model writes `[T1]`, `[D4]`, `[W2]` after facts. The backend keeps the referenced citations and
  stores them with the message. Ids are unique within a chat, so later answers can re-cite earlier
  sources.
- UI: citation badges in the text jump to the Sources panel; table sources have **View SQL** with
  a preview of the result rows.
- "Not found": the prompt forbids answering from general knowledge; with web search OFF the
  assistant must say the information is not in the uploaded sources.

### 6. Memory and persistence
- `backend/app/agent/runner.py`: before each answer, the last `HISTORY_MESSAGES` messages of **this
  chat** are loaded from SQLite. Earlier assistant messages carry a compact note of the SQL /
  documents they used, so follow-ups like "that store" or "my first question" can be resolved.
- Nothing lives only in RAM: chats, messages, citations and charts are in SQLite, tables in DuckDB,
  vectors in Chroma, so a backend restart keeps everything.

### 7. Chat export
- `GET /api/chats/{id}/export` (`backend/app/export/pdf.py`): every message in order with timestamp,
  web-search ON/OFF, the markdown answer (tables included), the chart as an image, and the Sources
  (including SQL) under each answer. Uses the DejaVu Sans font that ships with matplotlib so `₹` and
  other symbols render.

### Bonus
- **Web search toggle:** sent with each message and stored on it. When OFF, the `web_search` tool is
  not given to the agent at all, so the web cannot be used. When ON, Tavily results become `[W…]`
  citations with title and URL.
- **Multiple chats:** chats are listed by last activity; each answer only sees its own chat's history.
- **Charts:** `make_chart(sql, chart_type, label_column, value_column, title, x_label, y_label)` runs the
  SQL in DuckDB, so chart values come from the data, and the chart gets a `[T…]` citation with its SQL.
  The UI renders it with Recharts; the PDF export renders it with matplotlib.

---

## Design decisions

- **LLM writes SQL, DuckDB computes.** Rejected alternative: give the LLM the CSV rows (or a pandas
  agent) and let it compute. SQL gives exact numbers, scales beyond the context window, and the query
  itself is a citation the user can check.
- **Search all versions, then let the latest win.** Rejected alternative: index only the newest version
  of each document. That fails whenever a fact exists only in an older version (e.g. a section that
  was dropped in a later revision), which the assignment explicitly requires us to handle and flag.
- **Own SQLite message store instead of a LangGraph checkpointer.** The chat list, PDF export and
  citations need the messages anyway; keeping one source of truth avoids two stores getting out of
  sync.
- **Complete answers with live progress instead of token streaming.** Each step is a normal
  `ainvoke`, which keeps provider-specific tool-call metadata intact across steps; the UI still gets
  live status events over SSE.

---

## Known limitations and what I would improve

- Scanned PDFs (images without a text layer) are not supported: no OCR.
- Section detection uses heuristics (numbered headings, title-case short lines, DOCX heading styles).
  Unusual layouts may produce coarser sections; page numbers for PDFs are still exact.
- Document families are matched by title / file name. Two different documents with the same title
  would be treated as versions. A future version could confirm families with the LLM or an
  explicit "supersedes" field.
- The quality of SQL and of the version reasoning depends on the LLM; free-tier models can
  occasionally pick a wrong filter, and free-tier rate limits can slow down multi-step questions.
- All uploaded files are shared across chats (one workspace). Per-chat file scopes would be a
  natural next step.
- More time: automated evaluation suite over the 20 reference questions, token streaming of the final
  answer, auth/multi-user, Docker Compose.

---

## Project structure

```
backend/
  app/
    main.py              FastAPI app, CORS, routers, optional static frontend
    config.py            settings from .env
    db.py                SQLite: chats, messages, files
    llm.py               LLM factory (Gemini / Groq) + local FastEmbed embeddings
    ingest/
      __init__.py        upload → save → route to tables/documents; replace on re-upload
      tables.py          CSV → DuckDB, schema + join-key description, safe SELECT runner
      documents.py       PDF/DOCX/TXT parsing, date/version/family extraction, Chroma, version-aware search
    agent/
      prompts.py         system prompt built from the current uploads
      tools.py           run_sql, search_documents, make_chart, web_search
      context.py         per-request citations, chart, status events
      runner.py          LangGraph graph, memory from SQLite, answer events
    routers/             chats.py (chat, SSE, export), files.py (upload/list/delete)
    export/pdf.py        chat → PDF
  requirements.txt       direct dependencies
  requirements-lock.txt  exact tested versions
  .env.example
frontend/
  src/App.jsx, api.js, utils.js, components/ (Sidebar, ChatPanel, Message, Sources, ChartView)
evaluation/              chat1.pdf, chat2.pdf, chat3.pdf (exported from the app)
sample_data/             the assignment's VoltKart sample bundle (CSV tables, dated documents)
```

## Use of AI coding tools

This project was built with help from an AI coding assistant (Claude Code). The full, unedited
session logs are kept locally and are not part of this repository, as the assignment asks. They can
be opened during the live round.
