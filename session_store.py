import os
import sqlite3
import uuid

import config

DB_PATH = config.SESSION_DB_PATH


def _get_conn():
    os.makedirs(config.DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_session_db():
    conn = _get_conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            summary TEXT DEFAULT '',
            message_count INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (session_id) REFERENCES sessions(id)
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_messages_session
        ON messages(session_id, id)
    """)
    conn.commit()
    conn.close()


init_session_db()


def create_session() -> str:
    sid = str(uuid.uuid4())
    conn = _get_conn()
    conn.execute("INSERT INTO sessions (id) VALUES (?)", (sid,))
    conn.commit()
    conn.close()
    return sid


def get_session(session_id: str) -> dict | None:
    conn = _get_conn()
    row = conn.execute(
        "SELECT id, summary, message_count, created_at, updated_at FROM sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    conn.close()
    if not row:
        return None
    return {
        "id": row[0],
        "summary": row[1],
        "message_count": row[2],
        "created_at": row[3],
        "updated_at": row[4],
    }


def session_exists(session_id: str) -> bool:
    return get_session(session_id) is not None


def add_message(session_id: str, role: str, content: str) -> int:
    conn = _get_conn()
    conn.execute(
        "INSERT OR IGNORE INTO sessions (id) VALUES (?)", (session_id,)
    )
    conn.execute(
        "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
        (session_id, role, content),
    )
    conn.execute(
        "UPDATE sessions SET message_count = message_count + 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (session_id,),
    )
    conn.commit()
    row = conn.execute("SELECT last_insert_rowid()").fetchone()
    conn.close()
    return row[0]


def get_recent_window(session_id: str, window_size: int) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT id, role, content, created_at FROM messages "
        "WHERE session_id = ? ORDER BY id DESC LIMIT ?",
        (session_id, window_size),
    ).fetchall()
    conn.close()
    rows.reverse()
    return [{"id": r[0], "role": r[1], "content": r[2], "created_at": r[3]} for r in rows]


def get_unsummarized_messages(session_id: str, window_size: int) -> list[dict]:
    conn = _get_conn()
    session = conn.execute(
        "SELECT message_count FROM sessions WHERE id = ?", (session_id,)
    ).fetchone()
    if not session:
        conn.close()
        return []
    total = session[0]
    if total <= window_size:
        conn.close()
        return []
    limit = total - window_size
    rows = conn.execute(
        "SELECT id, role, content FROM messages "
        "WHERE session_id = ? ORDER BY id ASC LIMIT ?",
        (session_id, limit),
    ).fetchall()
    conn.close()
    return [{"id": r[0], "role": r[1], "content": r[2]} for r in rows]


def get_all_messages(session_id: str) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT id, role, content, created_at FROM messages "
        "WHERE session_id = ? ORDER BY id ASC",
        (session_id,),
    ).fetchall()
    conn.close()
    return [{"id": r[0], "role": r[1], "content": r[2], "created_at": r[3]} for r in rows]


def update_summary(session_id: str, new_summary: str):
    conn = _get_conn()
    conn.execute(
        "UPDATE sessions SET summary = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (new_summary, session_id),
    )
    conn.commit()
    conn.close()


def delete_session(session_id: str):
    conn = _get_conn()
    conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
    conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
    conn.commit()
    conn.close()


def list_sessions() -> list[dict]:
    conn = _get_conn()
    rows = conn.execute("""
        SELECT s.id, s.created_at, s.updated_at, s.message_count,
               (SELECT m.content FROM messages m
                WHERE m.session_id = s.id AND m.role = 'user'
                ORDER BY m.id ASC LIMIT 1) AS title
        FROM sessions s
        ORDER BY s.updated_at DESC
    """).fetchall()
    conn.close()
    return [
        {
            "id": r[0],
            "created_at": r[1],
            "updated_at": r[2],
            "message_count": r[3],
            "title": (r[4][:30] + "...") if r[4] and len(r[4]) > 30 else (r[4] or "新对话"),
        }
        for r in rows
    ]
