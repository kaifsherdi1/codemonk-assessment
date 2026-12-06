from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from .. import db
from ..agent.prompts import _doc_text
from ..ingest import ALLOWED_EXT, ingest_upload, remove_file

router = APIRouter(prefix="/api/files", tags=["files"])


def _public(f: dict, latest_ids: set[str]) -> dict:
    keep = ("id", "filename", "kind", "table_name", "row_count", "doc_title", "doc_family",
            "doc_date", "doc_version", "chunk_count", "uploaded_at")
    out = {k: f.get(k) for k in keep}
    out["is_latest"] = f["id"] in latest_ids if f["kind"] == "document" else None
    return out


def _latest_ids(files: list[dict]) -> set[str]:
    best: dict[str, dict] = {}
    for f in files:
        if f["kind"] != "document":
            continue
        cur = best.get(f["doc_family"])
        if cur is None or (f.get("doc_date") or "") > (cur.get("doc_date") or ""):
            best[f["doc_family"]] = f
    return {f["id"] for f in best.values()}


@router.get("")
def list_files():
    files = db.list_files()
    latest = _latest_ids(files)
    return [_public(f, latest) for f in files]


@router.post("")
async def upload(files: list[UploadFile] = File(...)):
    results = []
    for up in files:
        try:
            data = await up.read()
            if not data:
                raise ValueError("file is empty")
            rec = await run_in_threadpool(ingest_upload, up.filename or "upload", data)
            results.append({"filename": up.filename, "ok": True, "file": rec["id"]})
        except Exception as e:                       # noqa: BLE001 - reported per file to the UI
            results.append({"filename": up.filename, "ok": False, "error": str(e)})
    _doc_text.cache_clear()
    return {"results": results, "allowed": sorted(ALLOWED_EXT)}


@router.delete("/{file_id}")
def delete(file_id: str):
    f = db.get_file(file_id)
    if not f:
        raise HTTPException(404, "File not found")
    remove_file(f)
    _doc_text.cache_clear()
    return {"ok": True}
