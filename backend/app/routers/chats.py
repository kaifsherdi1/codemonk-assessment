import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from .. import db
from ..agent import runner
from ..export.pdf import export_chat_pdf

router = APIRouter(prefix="/api/chats", tags=["chats"])


class NewChat(BaseModel):
    title: str | None = None


class SendMessage(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    web_search: bool = False


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


def _require_chat(chat_id: str) -> dict:
    chat = db.get_chat(chat_id)
    if not chat:
        raise HTTPException(404, "Chat not found")
    return chat


@router.get("")
def list_chats():
    return db.list_chats()


@router.post("")
def create_chat(body: NewChat | None = None):
    return db.create_chat((body.title if body and body.title else None) or "New chat")


@router.get("/{chat_id}")
def get_chat(chat_id: str):
    chat = _require_chat(chat_id)
    return {**chat, "messages": db.list_messages(chat_id)}


@router.delete("/{chat_id}")
def delete_chat(chat_id: str):
    _require_chat(chat_id)
    db.delete_chat(chat_id)
    return {"ok": True}


@router.post("/{chat_id}/messages")
async def send_message(chat_id: str, body: SendMessage):
    chat = _require_chat(chat_id)
    question = body.content.strip()

    async def stream():
        user_msg = db.add_message(chat_id, "user", question, web_search=body.web_search)
        if chat["title"] == "New chat":
            title = question if len(question) <= 60 else question[:57].rstrip() + "..."
            db.rename_chat(chat_id, title)
        yield _sse({"type": "user_message", "message": user_msg})
        async for ev in runner.answer(chat_id, question, body.web_search):
            if ev["type"] == "final":
                msg = db.add_message(chat_id, "assistant", ev["content"], ev["citations"],
                                     ev["chart"], web_search=body.web_search)
                yield _sse({"type": "done", "message": msg})
            elif ev["type"] == "error":
                msg = db.add_message(chat_id, "assistant", f"**Error:** {ev['text']}",
                                     web_search=body.web_search)
                yield _sse({"type": "error", "text": ev["text"], "message": msg})
            else:
                yield _sse(ev)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/{chat_id}/export")
def export_pdf(chat_id: str):
    chat = _require_chat(chat_id)
    pdf = export_chat_pdf(chat_id)
    safe = "".join(ch if ch.isalnum() or ch in "-_ " else "_" for ch in chat["title"])[:50].strip() or "chat"
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{safe}.pdf"'})
