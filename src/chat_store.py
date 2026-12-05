"""Chat history ko SQLite database (chats.db) mein save karta hai.

SQLite Python ke saath pehle se aati hai, alag install karne ki zaroorat nahi.
Har chat ek browser session ki hoti hai, is liye ek user ki chats doosre ko nazar nahi aatin.
"""
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone

from src.config import BASE_DIR

DB_PATH = BASE_DIR / "chats.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    id         TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    title      TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chats_session ON chats(session_id, updated_at);

CREATE TABLE IF NOT EXISTS messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id    TEXT NOT NULL,
    role       TEXT NOT NULL,          -- 'user' ya 'bot'
    content    TEXT NOT NULL,
    sources    TEXT,                   -- JSON list (sirf bot ke messages ke liye)
    feedback   TEXT,                   -- 'like', 'dislike' ya khali (sirf bot ke messages ke liye)
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, id);

CREATE TABLE IF NOT EXISTS tests (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    doc        TEXT NOT NULL,
    score      INTEGER NOT NULL,
    total      INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tests_session ON tests(session_id, id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with closing(_connect()) as conn, conn:
        conn.executescript(SCHEMA)
        # Purani chats.db (jis mein feedback column nahi) ko bina data khoye update karo
        columns = [row["name"] for row in conn.execute("PRAGMA table_info(messages)")]
        if "feedback" not in columns:
            conn.execute("ALTER TABLE messages ADD COLUMN feedback TEXT")


init_db()


def make_title(question: str) -> str:
    """Pehle sawal se chat ka naam banata hai (ChatGPT ki tarah)."""
    text = " ".join(question.split())
    if not text:
        return "New chat"
    return text if len(text) <= 40 else text[:40].rstrip() + "…"


def create_chat(session_id: str, title: str) -> str:
    chat_id = uuid.uuid4().hex
    now = _now()
    with closing(_connect()) as conn, conn:
        conn.execute(
            "INSERT INTO chats (id, session_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (chat_id, session_id, title, now, now),
        )
    return chat_id


def get_chat(session_id: str, chat_id: str):
    """Chat tab hi milti hai jab woh isi session ki ho, warna None."""
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT id, title FROM chats WHERE id = ? AND session_id = ?", (chat_id, session_id)
        ).fetchone()
    return dict(row) if row else None


def add_message(chat_id: str, role: str, content: str, sources=None) -> int:
    now = _now()
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO messages (chat_id, role, content, sources, created_at) VALUES (?, ?, ?, ?, ?)",
            (chat_id, role, content, json.dumps(sources, ensure_ascii=False) if sources else None, now),
        )
        conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
        return cur.lastrowid


def list_chats(session_id: str, limit: int = 200):
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT id, title, updated_at FROM chats WHERE session_id = ? "
            "ORDER BY updated_at DESC, rowid DESC LIMIT ?",
            (session_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def get_messages(session_id: str, chat_id: str):
    if not get_chat(session_id, chat_id):
        return []
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT id, role, content, sources, feedback, created_at FROM messages WHERE chat_id = ? ORDER BY id",
            (chat_id,),
        ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["sources"] = json.loads(item["sources"]) if item["sources"] else []
        out.append(item)
    return out


def delete_chat(session_id: str, chat_id: str) -> bool:
    if not get_chat(session_id, chat_id):
        return False
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM messages WHERE chat_id = ?", (chat_id,))
        conn.execute("DELETE FROM chats WHERE id = ? AND session_id = ?", (chat_id, session_id))
    return True


def set_feedback(session_id: str, message_id: int, value) -> bool:
    """Bot ke jawab par like / dislike save karta hai (value=None matlab feedback hata do).

    Sirf isi session ki chat ka message badal sakta hai. Na milne par False.
    """
    if value not in (None, "like", "dislike"):
        raise ValueError("value must be 'like', 'dislike' or None")
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "UPDATE messages SET feedback = ? WHERE id = ? AND role = 'bot' "
            "AND chat_id IN (SELECT id FROM chats WHERE session_id = ?)",
            (value, message_id, session_id),
        )
        return cur.rowcount > 0


def add_test(session_id: str, doc: str, score: int, total: int) -> int:
    """MCQ test ka nateeja save karta hai."""
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO tests (session_id, doc, score, total, created_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, doc, score, total, _now()),
        )
        return cur.lastrowid


def list_tests(session_id: str, limit: int = 5):
    """Is user ke pichle tests (nayi pehle)."""
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT id, doc, score, total, created_at FROM tests WHERE session_id = ? ORDER BY id DESC LIMIT ?",
            (session_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]