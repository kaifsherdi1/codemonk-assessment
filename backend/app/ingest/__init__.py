"""File ingestion: CSV tables into DuckDB, documents into Chroma."""
import shutil
from pathlib import Path

from .. import db
from ..config import UPLOAD_DIR
from . import documents, tables

TABLE_EXT = {".csv"}
DOC_EXT = {".pdf", ".docx", ".txt", ".md"}
ALLOWED_EXT = TABLE_EXT | DOC_EXT


def remove_file(f: dict) -> None:
    if f["kind"] == "table" and f.get("table_name"):
        tables.drop_table(f["table_name"])
    elif f["kind"] == "document":
        documents.delete_document_chunks(f["id"])
    try:
        Path(f["stored_path"]).unlink(missing_ok=True)
    except OSError:
        pass
    db.delete_file(f["id"])


def ingest_upload(filename: str, data: bytes) -> dict:
    """Save an uploaded file and index it. Re-uploading the same file name replaces it."""
    filename = Path(filename).name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise ValueError(f"{filename}: unsupported type. Allowed: {', '.join(sorted(ALLOWED_EXT))}")

    old = db.find_file_by_name(filename)
    if old:
        remove_file(old)

    file_id = db.new_id()
    stored = UPLOAD_DIR / f"{file_id}_{filename}"
    stored.write_bytes(data)

    try:
        if ext in TABLE_EXT:
            name, rows = tables.ingest_csv(stored, filename)
            return db.add_file(id=file_id, filename=filename, kind="table", stored_path=str(stored),
                               table_name=name, row_count=rows)
        meta = documents.ingest_document(stored, filename, file_id)
        return db.add_file(id=file_id, filename=filename, kind="document",
                           stored_path=str(stored), **meta)
    except Exception:
        stored.unlink(missing_ok=True)
        if ext in DOC_EXT:
            documents.delete_document_chunks(file_id)
        raise


def clear_all() -> None:
    for f in db.list_files():
        remove_file(f)
    shutil.rmtree(UPLOAD_DIR, ignore_errors=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
