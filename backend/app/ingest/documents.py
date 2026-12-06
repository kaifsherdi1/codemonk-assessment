"""Dated documents (PDF / DOCX / TXT / MD) -> section chunks in Chroma.

For every document we extract, without any file-specific rules:
  * title          - first meaningful line
  * document date  - "Document Date:", "Effective Date:", ... in the body, else a date in the file name
  * version        - "Version: x" if present
  * family         - documents that are versions of each other share a family
                     (same normalised title OR same file name once the date is removed)
Chunks keep page (PDF) and section heading so citations can point at them.
"""
import re
import threading
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from dateutil import parser as dateparser

from .. import db
from ..config import CHROMA_DIR
from ..llm import get_embeddings

MAX_CHUNK_CHARS = 1200


@dataclass
class Block:
    text: str
    page: int | None = None
    heading: bool = False


# ------------------------------------------------------------ extraction
def _is_heading_line(line: str) -> bool:
    s = line.strip()
    if not (2 <= len(s) <= 70) or s[0] in "-*•–·>" or s[-1] in ".,;:":
        return False
    if ":" in s or s.count(",") > 0:
        return False
    words = s.split()
    if len(words) > 8:
        return False
    if re.match(r"^(\d+(\.\d+)*[.)]?|[IVX]+\.|[A-Z]\.)\s+\S", s):      # "1. Return Window"
        return True
    if not s[0].isupper():
        return False
    significant = [w for w in words if len(w) > 3]
    if not significant:
        return len(words) <= 3 and s[0].isupper()
    caps = sum(1 for w in significant if w[0].isupper())
    return caps / len(significant) >= 0.6


def _blocks_pdf(path: Path) -> list[Block]:
    from pypdf import PdfReader
    blocks = []
    for i, page in enumerate(PdfReader(str(path)).pages, start=1):
        text = page.extract_text() or ""
        para: list[str] = []
        for line in text.splitlines():
            if not line.strip():
                continue
            if _is_heading_line(line):
                if para:
                    blocks.append(Block(" ".join(para), i))
                    para = []
                blocks.append(Block(line.strip(), i, heading=True))
            elif para and (line.lstrip().startswith(("-", "•", "*"))
                           or re.match(r"^[A-Z][\w /&]{0,30}:\s", line.strip())):  # "Version: 1.0"
                blocks.append(Block(" ".join(para), i))
                para = [line.strip()]
            else:
                para.append(line.strip())
        if para:
            blocks.append(Block(" ".join(para), i))
    return blocks


def _blocks_docx(path: Path) -> list[Block]:
    import docx
    d = docx.Document(str(path))
    blocks = []
    for p in d.paragraphs:
        text = p.text.strip()
        if not text:
            continue
        style = (p.style.name or "").lower() if p.style is not None else ""
        is_list = "list" in style or p._p.pPr is not None and p._p.pPr.numPr is not None
        heading = style.startswith(("heading", "title")) or (not is_list and _is_heading_line(text))
        blocks.append(Block(("- " + text) if is_list else text, None, heading))
    for table in d.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                blocks.append(Block(" | ".join(cells)))
    return blocks


def _blocks_text(path: Path) -> list[Block]:
    raw = path.read_text(encoding="utf-8", errors="replace").splitlines()
    blocks = []
    for i, line in enumerate(raw):
        s = line.strip()
        if not s or re.fullmatch(r"[=\-_*#~]{3,}", s):
            continue
        nxt = raw[i + 1].strip() if i + 1 < len(raw) else ""
        if s.startswith("#"):
            blocks.append(Block(s.lstrip("#").strip(), heading=True))
        elif re.fullmatch(r"[=\-~]{3,}", nxt) or _is_heading_line(s):
            blocks.append(Block(s, heading=True))
        else:
            blocks.append(Block(s))
    return blocks


def raw_text(path: Path) -> str:
    """Plain text with original line breaks (used for date/version detection)."""
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
    if path.suffix.lower() == ".docx":
        import docx
        return "\n".join(p.text for p in docx.Document(str(path)).paragraphs)
    return path.read_text(encoding="utf-8", errors="replace")


def extract_blocks(path: Path) -> list[Block]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _blocks_pdf(path)
    if ext == ".docx":
        return _blocks_docx(path)
    return _blocks_text(path)


# ------------------------------------------------------------- metadata
_DATE_LABEL = re.compile(
    r"(?im)^\W*(?:document|effective|issue|issued|revision|revised|publication|published|"
    r"release|last\s+updated|updated|policy)\s*(?:date|on)?\s*[:\-]\s*(.+)$")


_MONTHS = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE_FORMS = [
    r"\d{4}-\d{1,2}-\d{1,2}",                          # 2025-09-01
    rf"\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTHS},?\s+\d{{4}}",   # 1 April 2024
    rf"{_MONTHS}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}",   # April 1, 2024
    r"\d{1,2}[/.]\d{1,2}[/.]\d{4}",                    # 01/04/2024 (day first)
]


def _parse_date(text: str) -> str | None:
    for i, form in enumerate(_DATE_FORMS):
        m = re.search(form, text, re.IGNORECASE)
        if not m:
            continue
        try:
            if i == 0:                                  # ISO: year-month-day, never day-first
                y, mo, d = (int(x) for x in m.group(0).split("-"))
                return date(y, mo, d).isoformat()
            return dateparser.parse(m.group(0), dayfirst=True).date().isoformat()
        except (ValueError, OverflowError):
            continue
    return None


def extract_date(full_text: str, filename: str) -> str | None:
    head = "\n".join(full_text.splitlines()[:60])
    for m in _DATE_LABEL.finditer(head):
        d = _parse_date(m.group(1))
        if d:
            return d
    m = re.search(r"(\d{4})[-_.]?(\d{2})[-_.]?(\d{2})", Path(filename).stem)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None


def extract_version(full_text: str) -> str | None:
    m = re.search(r"(?im)^\W*version\s*(?:no\.?|number)?\s*[:\-]?\s*([\w.\-]+)", full_text)
    return m.group(1) if m else None


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def family_keys(title: str, filename: str) -> set[str]:
    stem = Path(filename).stem
    stem = re.sub(r"\d{4}[-_.]?\d{2}[-_.]?\d{2}", " ", stem)                 # dates
    stem = re.sub(r"(?i)\b(v|ver|version)[\s_-]?\d+(\.\d+)*\b", " ", stem)  # v2, version_3
    stem = re.sub(r"(?i)\b(final|draft|copy|latest|new|old|rev\d*)\b", " ", stem.replace("_", " "))
    keys = {k for k in (_norm(title), _norm(stem)) if len(k) >= 4}
    return keys or {_norm(Path(filename).stem)}


def assign_family(keys: set[str], title: str) -> str:
    import json
    for f in db.list_files("document"):
        existing = set(json.loads(f.get("family_keys") or "[]"))
        if existing & keys:
            return f["doc_family"]
    title = title.strip()
    if title.isupper():
        title = title.title()
    return title or sorted(keys)[0]


# -------------------------------------------------------------- chunking
def build_chunks(blocks: list[Block], title: str) -> list[dict]:
    """Group blocks into (section, page) chunks; split long sections."""
    chunks: list[dict] = []
    section, page, buf = title, None, []

    def flush():
        body = "\n".join(buf).strip()
        if not body:
            return
        for piece in _split(body):
            chunks.append({"section": section, "page": page, "text": piece})

    for b in blocks:
        if b.heading:
            flush()
            buf = []
            section, page = b.text, b.page
            continue
        if b.page != page and buf:
            flush()
            buf = []
        page = b.page if b.page is not None else page
        buf.append(b.text)
    flush()
    return chunks


def _split(text: str) -> list[str]:
    if len(text) <= MAX_CHUNK_CHARS:
        return [text]
    parts, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+|\n", text):
        if len(cur) + len(sent) > MAX_CHUNK_CHARS and cur:
            parts.append(cur.strip())
            cur = cur[-150:]          # small overlap
        cur += " " + sent
    if cur.strip():
        parts.append(cur.strip())
    return parts


# ---------------------------------------------------------------- Chroma
_vs_lock = threading.Lock()


@lru_cache(maxsize=1)
def vectorstore():
    from langchain_chroma import Chroma
    return Chroma(collection_name="documents", embedding_function=get_embeddings(),
                  persist_directory=str(CHROMA_DIR),
                  collection_metadata={"hnsw:space": "cosine"})


def ingest_document(path: Path, filename: str, file_id: str) -> dict:
    blocks = extract_blocks(path)
    if not blocks:
        raise ValueError("No text could be extracted (scanned PDFs without a text layer are not supported).")
    full_text = raw_text(path) or "\n".join(b.text for b in blocks)
    title = next((b.text for b in blocks if len(b.text) > 3), Path(filename).stem)
    title = re.sub(r"\s+", " ", title).strip()[:120]
    doc_date = extract_date(full_text, filename)
    version = extract_version(full_text)
    keys = family_keys(title, filename)
    family = assign_family(keys, title)

    chunks = build_chunks(blocks, title)
    texts, metas, ids = [], [], []
    for i, c in enumerate(chunks):
        header = f"{title} | document date {doc_date or 'unknown'} | section: {c['section']}"
        texts.append(f"{header}\n{c['text']}")
        metas.append({"file_id": file_id, "filename": filename, "title": title, "family": family,
                      "doc_date": doc_date or "", "version": version or "",
                      "page": c["page"] or 0, "section": c["section"], "order": i,
                      "body": c["text"]})
        ids.append(f"{file_id}:{i}")
    with _vs_lock:
        vectorstore().add_texts(texts, metadatas=metas, ids=ids)
    return {"doc_title": title, "doc_family": family, "family_keys": keys,
            "doc_date": doc_date, "doc_version": version, "chunk_count": len(chunks)}


def delete_document_chunks(file_id: str) -> None:
    with _vs_lock:
        vs = vectorstore()
        got = vs.get(where={"file_id": file_id})
        if got and got.get("ids"):
            vs.delete(ids=got["ids"])


# ---------------------------------------------------------------- search
def _versions(family: str) -> list[dict]:
    files = [f for f in db.list_files("document") if f["doc_family"] == family]
    return sorted(files, key=lambda f: f.get("doc_date") or "", reverse=True)


SMALL_DOC_CHUNKS = 10      # versions with at most this many chunks are returned whole
_STOP = {"what", "which", "when", "where", "who", "whom", "does", "will", "with", "that", "this",
         "there", "their", "about", "from", "have", "many", "much", "long", "soon", "must", "should",
         "would", "could", "the", "and", "for", "are", "how", "any", "into", "your", "they", "than"}


def _keywords(query: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) >= 4 and w not in _STOP]


def _keyword_score(words: list[str], text: str) -> int:
    t = text.lower()
    return sum(1 for w in words if w[:5] in t)          # crude stemming: "report" ~ "reports"


def _version_passages(vs, query: str, file_id: str, per_version: int) -> list[dict]:
    with _vs_lock:
        got = vs.get(where={"file_id": file_id})
    metas = got.get("metadatas") or []
    if len(metas) > SMALL_DOC_CHUNKS:
        with _vs_lock:
            emb = vs.similarity_search_with_score(query, k=per_version, filter={"file_id": file_id})
        keep = {d.metadata.get("order") for d, _ in emb}
        words = _keywords(query)
        ranked = sorted(metas, key=lambda m: _keyword_score(words, m.get("body", "")), reverse=True)
        keep |= {m.get("order") for m in ranked[:3] if _keyword_score(words, m.get("body", "")) > 0}
        metas = [m for m in metas if m.get("order") in keep]
    return sorted(
        ({"section": m.get("section", ""), "page": m.get("page") or None,
          "text": m.get("body", ""), "order": m.get("order", 0)} for m in metas),
        key=lambda p: p["order"])


def search(query: str, k: int = 8, max_families: int = 3, per_version: int = 5) -> list[dict]:
    """Version-aware search.

    1. Find the best passages across ALL documents (embeddings + keyword match).
    2. For each matching document family, return passages from EVERY version (whole text for
       short documents), so the model can see what the latest version says - or that it is
       silent - and what older versions said.
    Returns families -> versions (newest first) -> passages.
    """
    vs = vectorstore()
    with _vs_lock:
        hits = vs.similarity_search_with_score(query, k=k)
    families: list[str] = []
    for doc, _ in hits:
        fam = doc.metadata.get("family")
        if fam and fam not in families:
            families.append(fam)
    # keyword fallback: a family whose text contains the query words but scored low on embeddings
    words = _keywords(query)
    if words:
        with _vs_lock:
            allm = vs.get().get("metadatas") or []
        best = sorted(allm, key=lambda m: _keyword_score(words, m.get("body", "")), reverse=True)[:3]
        for m in best:
            if _keyword_score(words, m.get("body", "")) >= max(2, len(words) // 2) \
                    and m.get("family") not in families:
                families.append(m["family"])
    families = families[:max_families]

    result = []
    for fam in families:
        versions = _versions(fam)
        fam_entry = {"family": fam, "versions": []}
        for idx, f in enumerate(versions):
            passages = _version_passages(vs, query, f["id"], per_version)
            fam_entry["versions"].append({
                "file_id": f["id"], "filename": f["filename"], "title": f["doc_title"],
                "doc_date": f.get("doc_date"), "version": f.get("doc_version"),
                "is_latest": idx == 0, "passages": passages})
        result.append(fam_entry)
    return result


def document_catalog() -> str:
    files = db.list_files("document")
    if not files:
        return "No documents have been uploaded."
    by_family: dict[str, list[dict]] = {}
    for f in files:
        by_family.setdefault(f["doc_family"], []).append(f)
    lines = []
    for fam, fs in by_family.items():
        fs = sorted(fs, key=lambda f: f.get("doc_date") or "", reverse=True)
        vers = "; ".join(
            f"{f['filename']} (date {f.get('doc_date') or 'unknown'}"
            f"{', version ' + f['doc_version'] if f.get('doc_version') else ''}"
            f"{', LATEST' if i == 0 else ''})" for i, f in enumerate(fs))
        lines.append(f"- {fam}: {vers}")
    return "\n".join(lines)


def read_full_text(file_id: str) -> str:
    f = db.get_file(file_id)
    return "\n".join(b.text for b in extract_blocks(Path(f["stored_path"]))) if f else ""
