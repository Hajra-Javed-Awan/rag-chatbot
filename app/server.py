"""FastAPI backend: web dashboard ko RAG pipeline aur metrics se jorta hai.

Run (rag-chatbot root folder se):
    uvicorn app.server:app --reload
Phir browser mein kholen: http://127.0.0.1:8000
"""
import csv
import json
import re
import shutil
from pathlib import Path

from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.config import BASE_DIR, DATA_DIR
from src import chat_store
from src.vector_store import delete_collection, list_sources, session_collection

WEB_DIR = BASE_DIR / "web"
UPLOAD_DIR = BASE_DIR / "uploads"
METRICS_CSV = BASE_DIR / "eval" / "results" / "metrics.csv"

ALLOWED_EXT = {".pdf", ".docx", ".csv", ".txt", ".md"}
MAX_UPLOAD_MB = 20

app = FastAPI(title="RAG Chatbot Dashboard")
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


class Question(BaseModel):
    question: str
    # Optional hint from voice input: english / urdu (server ise ignore karta hai)
    lang: str | None = None
    # Kis chat mein sawal hai. None = nayi chat banao (pehla sawal)
    chat_id: str | None = None
    # Sidebar mein chuni hui file (summary / key points / questions isi se banenge)
    doc: str | None = None
    # Do files ka muqabla: [file_a, file_b]
    compare: list[str] | None = None


class McqRequest(BaseModel):
    doc: str | None = None  # sidebar mein chuni hui file


class TestResult(BaseModel):
    doc: str
    score: int
    total: int


class Feedback(BaseModel):
    value: str | None = None  # "like", "dislike" ya None (feedback hata do)


def _clean_chat_id(chat_id):
    """Chat id sirf 32 hex characters ho."""
    if chat_id is None:
        return None
    if not re.fullmatch(r"[a-f0-9]{32}", chat_id):
        raise HTTPException(status_code=400, detail="Invalid chat ID.")
    return chat_id


def _require_sid(sid):
    sid = _clean_sid(sid)
    if not sid:
        raise HTTPException(status_code=400, detail="Session ID is missing.")
    return sid


def _clean_sid(sid):
    """Session id sirf letters/numbers ho (folder ya DB name mein ghalat cheez na jaye)."""
    if sid is None:
        return None
    if not re.fullmatch(r"[A-Za-z0-9]{8,64}", sid):
        raise HTTPException(status_code=400, detail="Invalid session ID.")
    return sid


@app.get("/")
def home():
    return FileResponse(WEB_DIR / "index.html")


def _clean_compare(compare):
    """Muqabla: sirf do (lambai ke hisaab se theek) file naam, warna None."""
    if not compare:
        return None
    if len(compare) != 2 or any((not isinstance(c, str)) or not c or len(c) > 255 for c in compare):
        raise HTTPException(status_code=400, detail="Choose exactly two files to compare.")
    return compare


def _save_exchange(sid, chat_id, question, result):
    """Sawal aur jawab chat history mein save karo (jawab kamyab aane ke baad hi)."""
    if not sid:
        return result
    if chat_id and not chat_store.get_chat(sid, chat_id):
        chat_id = None  # chat delete ho chuki ya is session ki nahi: nayi chat banao
    if not chat_id:
        chat_id = chat_store.create_chat(sid, chat_store.make_title(question))
    chat_store.add_message(chat_id, "user", question)
    message_id = chat_store.add_message(chat_id, "bot", result["answer"], result.get("sources"))
    return {**result, "chat_id": chat_id, "message_id": message_id}


@app.post("/api/ask")
def ask_endpoint(q: Question, x_session_id: str | None = Header(default=None)):
    """Sawal leta hai, poora jawab + sources ek saath wapas karta hai."""
    question = q.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="The question is empty.")
    sid = _clean_sid(x_session_id)
    chat_id = _clean_chat_id(q.chat_id)
    compare = _clean_compare(q.compare)
    try:
        from src.pipeline import ask  # lazy import
    except ImportError:
        raise HTTPException(status_code=501, detail="src/pipeline.py does not exist yet.")
    doc = q.doc if q.doc and len(q.doc) <= 255 else None
    # q.lang (dropdown) jaan bujh kar ignore: jawab ki zubaan sawal ke text se tay hoti hai
    try:
        result = ask(question, sid, None, doc, compare)
    except Exception as e:
        # "Internal Server Error" ke bajaye asli wajah chat mein dikhao (aur terminal mein bhi print hoga)
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")
    return _save_exchange(sid, chat_id, question, result)


@app.post("/api/ask/stream")
def ask_stream_endpoint(q: Question, x_session_id: str | None = Header(default=None)):
    """Jawab lafz ba lafz (NDJSON: har line ek JSON event). Aakhri event 'done' mein poora result."""
    question = q.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="The question is empty.")
    sid = _clean_sid(x_session_id)
    chat_id = _clean_chat_id(q.chat_id)
    compare = _clean_compare(q.compare)
    try:
        from src.pipeline import ask_stream  # lazy import
    except ImportError:
        raise HTTPException(status_code=501, detail="src/pipeline.py does not exist yet.")
    doc = q.doc if q.doc and len(q.doc) <= 255 else None

    def line(event):
        return json.dumps(event, ensure_ascii=False) + "\n"

    def events():
        try:
            for ev in ask_stream(question, sid, doc, compare):
                if ev["type"] == "done":
                    yield line({"type": "done", "result": _save_exchange(sid, chat_id, question, ev["result"])})
                else:
                    yield line(ev)
        except Exception as e:
            import traceback

            traceback.print_exc()
            yield line({"type": "error", "detail": f"{type(e).__name__}: {e}"})

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/tests")
def save_test_endpoint(body: TestResult, x_session_id: str | None = Header(default=None)):
    """MCQ test ka score save karta hai (history ke liye)."""
    sid = _require_sid(x_session_id)
    if not (0 < body.total <= 50 and 0 <= body.score <= body.total) or not body.doc or len(body.doc) > 255:
        raise HTTPException(status_code=400, detail="Invalid test result.")
    return {"ok": True, "id": chat_store.add_test(sid, body.doc, body.score, body.total)}


@app.get("/api/tests")
def list_tests_endpoint(x_session_id: str | None = Header(default=None)):
    """Pichle 5 MCQ tests."""
    sid = _require_sid(x_session_id)
    return {"tests": chat_store.list_tests(sid, 5)}


@app.post("/api/mcq")
def mcq_endpoint(body: McqRequest, x_session_id: str | None = Header(default=None)):
    """MCQ Test Mode: chuni hui PDF se 10 MCQs (sawal, 4 options, sahi jawab)."""
    sid = _clean_sid(x_session_id)
    doc = body.doc if body.doc and len(body.doc) <= 255 else None
    from src.mcq import McqError, generate_mcqs  # lazy import

    try:
        name, questions = generate_mcqs(sid, doc)
    except McqError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"doc": name, "questions": questions}


@app.get("/api/chats")
def list_chats_endpoint(x_session_id: str | None = Header(default=None)):
    """Left sidebar ke liye: is user ki saari chats (nayi pehle)."""
    sid = _require_sid(x_session_id)
    return {"chats": chat_store.list_chats(sid)}


@app.get("/api/chats/{chat_id}")
def get_chat_endpoint(chat_id: str, x_session_id: str | None = Header(default=None)):
    """Ek purani chat ke saare messages."""
    sid = _require_sid(x_session_id)
    cid = _clean_chat_id(chat_id)
    chat = chat_store.get_chat(sid, cid)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found.")
    return {"chat_id": cid, "title": chat["title"], "messages": chat_store.get_messages(sid, cid)}


@app.delete("/api/chats/{chat_id}")
def delete_chat_endpoint(chat_id: str, x_session_id: str | None = Header(default=None)):
    sid = _require_sid(x_session_id)
    cid = _clean_chat_id(chat_id)
    if not chat_store.delete_chat(sid, cid):
        raise HTTPException(status_code=404, detail="Chat not found.")
    return {"ok": True}


@app.post("/api/messages/{message_id}/feedback")
def feedback_endpoint(message_id: int, body: Feedback, x_session_id: str | None = Header(default=None)):
    """Jawab par Like / Dislike save karta hai."""
    sid = _require_sid(x_session_id)
    if body.value not in (None, "like", "dislike"):
        raise HTTPException(status_code=400, detail="Feedback must be 'like', 'dislike' or null.")
    if not chat_store.set_feedback(sid, message_id, body.value):
        raise HTTPException(status_code=404, detail="Message not found.")
    return {"ok": True, "value": body.value}


@app.post("/api/upload")
def upload_endpoint(
    file: UploadFile = File(...),
    x_session_id: str | None = Header(default=None),
):
    """User ki PDF/TXT/MD file leta hai aur us ki apni collection mein index kar deta hai."""
    sid = _clean_sid(x_session_id)
    if not sid:
        raise HTTPException(status_code=400, detail="Session ID is missing.")

    filename = Path(file.filename or "").name  # path tricks (../) se bachao
    ext = Path(filename).suffix.lower()
    if not filename or ext not in ALLOWED_EXT:
        raise HTTPException(status_code=400, detail="Only PDF, DOCX, CSV, TXT or MD files are allowed.")

    data = file.file.read(MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"The file must be smaller than {MAX_UPLOAD_MB} MB.")
    if not data:
        raise HTTPException(status_code=400, detail="The file is empty.")

    user_dir = UPLOAD_DIR / sid
    user_dir.mkdir(parents=True, exist_ok=True)
    path = user_dir / filename
    path.write_bytes(data)

    try:
        from src.uploads import ingest_file

        n_chunks = ingest_file(path, sid)
    except ValueError as e:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Could not process the file: {e}")

    return {"ok": True, "filename": filename, "chunks": n_chunks}


@app.post("/api/clear")
def clear_endpoint(x_session_id: str | None = Header(default=None)):
    """Is user ki uploaded files aur un ka index hata deta hai."""
    sid = _clean_sid(x_session_id)
    if not sid:
        raise HTTPException(status_code=400, detail="Session ID is missing.")
    delete_collection(session_collection(sid))
    shutil.rmtree(UPLOAD_DIR / sid, ignore_errors=True)
    return {"ok": True}


@app.get("/api/metrics")
def metrics_endpoint():
    """eval/results/metrics.csv ki rows JSON mein deta hai."""
    if not METRICS_CSV.exists():
        return {"rows": []}
    with open(METRICS_CSV, newline="", encoding="utf-8") as f:
        return {"rows": list(csv.DictReader(f))}


@app.get("/api/stats")
def stats_endpoint(x_session_id: str | None = Header(default=None)):
    """Sidebar ke liye: user ki uploaded files, warna default library ki files."""
    sid = _clean_sid(x_session_id)
    if sid:
        info = list_sources(session_collection(sid))
        if info["sources"]:
            return {"mode": "uploads", "documents": len(info["sources"]), "names": info["sources"]}

    files = [p for p in DATA_DIR.rglob("*") if p.suffix.lower() in ALLOWED_EXT]
    return {"mode": "library", "documents": len(files), "names": sorted(p.name for p in files)}