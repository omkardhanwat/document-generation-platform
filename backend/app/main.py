from __future__ import annotations
import logging, os, re, uuid, zipfile
from io import BytesIO
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
load_dotenv()

from .database import ChatSession, Document, Message, SessionLocal, init_db
from .documents import SUPPORTED, analyze, generate, replace_text
from .rag import index_document, retrieve
from .workflow import chat_graph

MAX_UPLOAD = 15 * 1024 * 1024
logger = logging.getLogger(__name__)
ALLOWED_ORIGINS = [x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if x.strip()]
app = FastAPI(title="Document Generation Platform", version="1.0.0", description="Session-based document understanding, editing, and generation POC")
app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Content-Type"])

@app.on_event("startup")
def startup(): init_db()

class ChatInput(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    document_id: str | None = None
class GenerateInput(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=30000)
    format: str
class Replacement(BaseModel): find: str = Field(min_length=1, max_length=2000); replace: str = Field(max_length=4000)
class EditInput(BaseModel): replacements: list[Replacement] = Field(min_length=1, max_length=100)

def _session(db, sid):
    item = db.get(ChatSession, sid)
    if item is None: raise HTTPException(404, "Session not found")
    return item

def _doc(db, sid, did):
    item = db.get(Document, did)
    if item is None or item.session_id != sid: raise HTTPException(404, "Document not found in this session")
    return item

def _message(m): return {"role": m.role, "content": m.content, "citations": m.citations or [], "created_at": m.created_at.isoformat()}

def _replacement_request(message: str):
    match = re.search(r"\breplace\s+(?:\"([^\"]+)\"|'([^']+)'|(.+?))\s+with\s+(?:\"([^\"]*)\"|'([^']*)'|(.+?))\s*[.!?]?\s*$", message, re.I)
    if not match: return None
    find = next((part for part in match.groups()[:3] if part is not None), "").strip()
    replacement = next((part for part in match.groups()[3:] if part is not None), "").strip()
    return {"find": find, "replace": replacement} if find else None

def _safe_zip(data: bytes):
    try:
        with zipfile.ZipFile(BytesIO(data)) as zf:
            if len(zf.infolist()) > 5000 or sum(i.file_size for i in zf.infolist()) > 80 * 1024 * 1024:
                raise HTTPException(413, "Expanded document is too large")
    except zipfile.BadZipFile as exc: raise HTTPException(400, "Document is not a valid Office Open XML file") from exc

@app.get("/api/health")
def health(): return {"status": "ok", "ai_enabled": bool(os.getenv("OPENAI_API_KEY")), "web_research_enabled": bool(os.getenv("TAVILY_API_KEY"))}

@app.post("/api/sessions")
def create_session():
    sid = str(uuid.uuid4())
    with SessionLocal() as db:
        db.add(ChatSession(id=sid)); db.commit()
    return {"id": sid, "messages": [], "documents": []}

@app.get("/api/sessions")
def list_sessions():
    with SessionLocal() as db:
        items = db.scalars(select(ChatSession).order_by(ChatSession.created_at.desc()).limit(50)).all()
        return {"sessions": [{"id": item.id, "created_at": item.created_at.isoformat()} for item in items]}

@app.get("/api/sessions/{sid}")
def get_session(sid: str):
    with SessionLocal() as db:
        item = _session(db, sid)
        return {"id": item.id, "created_at": item.created_at.isoformat(), "messages": [_message(m) for m in item.messages], "documents": [{"id": d.id, "filename": d.filename, "kind": d.analysis.get("kind"), "is_artifact": d.is_artifact} for d in item.documents]}

@app.delete("/api/sessions/{sid}")
def delete_session(sid: str):
    with SessionLocal() as db:
        item = _session(db, sid); db.delete(item); db.commit()
    return {"deleted": True}

@app.get("/api/sessions/{sid}/messages")
def messages(sid: str):
    with SessionLocal() as db:
        item = _session(db, sid); return {"messages": [_message(m) for m in item.messages]}

@app.post("/api/sessions/{sid}/chat")
def chat(sid: str, body: ChatInput):
    with SessionLocal() as db:
        item = _session(db, sid)
        history = [{"role": m.role, "content": m.content} for m in item.messages[-12:]]
        docs = [{"id": d.id, "filename": d.filename, "content": d.content_text} for d in item.documents if not d.is_artifact]
        selected_doc = _doc(db, sid, body.document_id) if body.document_id else None
        sources = retrieve(body.message, docs, session_id=sid)
        replacement = _replacement_request(body.message)
        if replacement:
            result = {"answer": "", "citations": []}
        else:
            chat_state = {"message": body.message, "history": history, "sources": sources}
            if selected_doc:
                chat_state.update({"document_text": selected_doc.content_text[:30000], "document_name": selected_doc.filename})
            try: result = chat_graph.invoke(chat_state)
            except Exception as exc:
                logger.exception("Chat workflow failed")
                raise HTTPException(502, "Chat workflow failed") from exc
        artifact_info = None
        edit_plan = [replacement] if replacement else result.get("edit_plan", [])
        if edit_plan:
            if not selected_doc:
                raise HTTPException(400, "Select an uploaded document before asking for a replacement edit.")
            source = selected_doc
            try:
                data, changed = replace_text(source.filename, source.binary_content, edit_plan, with_count=True)
                meta, text = analyze(source.filename, data)
            except Exception as exc:
                logger.exception("Conversational document edit failed for %s", source.filename)
                raise HTTPException(400, "Could not edit this Office document") from exc
            if not changed:
                raise HTTPException(400, "No matching text was found in the selected document; the source was not changed.")
            artifact_id = str(uuid.uuid4())
            out_name = f"edited-{source.filename}"
            artifact = Document(id=artifact_id, session_id=sid, filename=out_name, media_type=source.media_type, content_text=text, analysis=meta, binary_content=data, is_artifact=True)
            db.add(artifact)
            artifact_info = {"id": artifact_id, "filename": out_name, "kind": meta["kind"], "download_url": f"/api/sessions/{sid}/documents/{artifact_id}/download"}
            result["answer"] = f"I applied {changed} text change{'s' if changed != 1 else ''} to the selected document and saved an edited copy: {out_name}."
            artifact_info["replacements_applied"] = changed
        citations = result.get("citations", [])
        db.add(Message(session_id=sid, role="user", content=body.message, citations=[]))
        db.add(Message(session_id=sid, role="assistant", content=result["answer"], citations=citations))
        db.commit()
        if artifact_info:
            try: index_document(sid, artifact_info["id"], artifact_info["filename"], text)
            except Exception: pass
        saved = db.scalars(select(Message).where(Message.session_id == sid).order_by(Message.created_at, Message.id)).all()
        return {"reply": result["answer"], "citations": citations, "messages": [_message(m) for m in saved], "artifact": artifact_info}

@app.post("/api/sessions/{sid}/documents")
async def upload_document(sid: str, file: UploadFile = File(...)):
    incoming = Path(file.filename or "upload").name
    suffix = Path(incoming).suffix.lower()
    stem = incoming[:-len(suffix)] if suffix else incoming
    safe_stem = re.sub(r"[^A-Za-z0-9._ ()-]", "_", stem).strip(" .")[:150] or "upload"
    filename = f"{safe_stem}{suffix}"
    if Path(filename).suffix.lower() not in SUPPORTED: raise HTTPException(415, "Supported formats: DOCX, PPTX, XLSX")
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD: raise HTTPException(413, "File exceeds 15 MB")
    _safe_zip(data)
    try: meta, text = analyze(filename, data)
    except Exception as exc:
        logger.exception("Document analysis failed for %s", filename)
        raise HTTPException(400, "Could not analyze this Office document") from exc
    did = str(uuid.uuid4())
    with SessionLocal() as db:
        _session(db, sid)
        doc = Document(id=did, session_id=sid, filename=filename, media_type=file.content_type or "application/octet-stream", content_text=text, analysis=meta, binary_content=data)
        db.add(doc); db.commit()
    try: index_document(sid, did, filename, text)
    except Exception: pass
    return {"id": did, "filename": filename, "kind": meta["kind"], "summary": {k: v for k, v in meta.items() if k not in ("paragraphs", "slides", "sheets", "tables")}, "analysis": meta, "text": text[:12000]}

@app.get("/api/sessions/{sid}/documents/{did}")
def get_document(sid: str, did: str):
    with SessionLocal() as db:
        doc = _doc(db, sid, did)
        return {"id": doc.id, "filename": doc.filename, "kind": doc.analysis.get("kind"), "is_artifact": doc.is_artifact, "analysis": doc.analysis, "text": doc.content_text[:12000]}

@app.get("/api/sessions/{sid}/documents")
def list_documents(sid: str):
    with SessionLocal() as db:
        item = _session(db, sid)
        return {"documents": [{"id": d.id, "filename": d.filename, "kind": d.analysis.get("kind"), "is_artifact": d.is_artifact, "created_at": d.created_at.isoformat()} for d in item.documents]}

@app.get("/api/sessions/{sid}/documents/{did}/download")
def download_document(sid: str, did: str):
    with SessionLocal() as db:
        doc = _doc(db, sid, did)
        return Response(doc.binary_content, media_type=doc.media_type, headers={"Content-Disposition": f'attachment; filename="{doc.filename}"'})

@app.patch("/api/sessions/{sid}/documents/{did}")
def edit_document(sid: str, did: str, body: EditInput):
    with SessionLocal() as db:
        source = _doc(db, sid, did)
        replacements = [r.model_dump() for r in body.replacements]
        if any(not r["find"].strip() for r in replacements): raise HTTPException(400, "Find text cannot be blank")
        try:
            data, changed = replace_text(source.filename, source.binary_content, replacements, with_count=True)
            meta, text = analyze(source.filename, data)
        except Exception as exc:
            logger.exception("Document edit failed for %s", source.filename)
            raise HTTPException(400, "Could not edit this Office document") from exc
        if not changed: raise HTTPException(400, "No matching text was found in the selected document; the source was not changed.")
        artifact_id = str(uuid.uuid4()); out_name = f"edited-{source.filename}"
        artifact = Document(id=artifact_id, session_id=sid, filename=out_name, media_type=source.media_type, content_text=text, analysis=meta, binary_content=data, is_artifact=True)
        db.add(artifact); db.commit()
        try: index_document(sid, artifact_id, out_name, text)
        except Exception: pass
        return {"id": artifact_id, "filename": out_name, "analysis": meta, "text": text[:12000], "replacements_applied": changed, "download_url": f"/api/sessions/{sid}/documents/{artifact_id}/download", "preservation_note": "Office layout and formatting are retained where text objects are edited. Replacement text takes the formatting of the first affected text run."}

@app.post("/api/sessions/{sid}/generate")
def generate_file(sid: str, body: GenerateInput):
    with SessionLocal() as db:
        _session(db, sid)
        try: data, media = generate(body.title, body.content, body.format)
        except ValueError as exc: raise HTTPException(400, str(exc)) from exc
        ext = body.format.lower().lstrip("."); filename = re.sub(r"[^a-zA-Z0-9._-]+", "-", body.title).strip("-.")[:100] or "generated"
        did = str(uuid.uuid4()); filename = f"{filename}.{ext}"; meta, extracted = analyze(filename, data)
        db.add(Document(id=did, session_id=sid, filename=filename, media_type=media, content_text=extracted, analysis=meta, binary_content=data, is_artifact=True)); db.commit()
        try: index_document(sid, did, filename, extracted)
        except Exception: pass
        return {"id": did, "filename": filename, "download_url": f"/api/sessions/{sid}/documents/{did}/download", "kind": meta["kind"]}
