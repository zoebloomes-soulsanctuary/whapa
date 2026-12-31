"""SQLite storage for profile, conversations and messages."""
import os
import sqlite3
import threading
import time

_lock = threading.Lock()


def _path():
    data_dir = os.environ.get("PERSONAL_AI_DATA_DIR", "/data")
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, "personal_ai.db")


def _connect():
    con = sqlite3.connect(_path())
    con.row_factory = sqlite3.Row
    return con


def init():
    with _lock, _connect() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                name TEXT NOT NULL DEFAULT '',
                income_goal TEXT NOT NULL DEFAULT '',
                workbook TEXT NOT NULL DEFAULT '',
                podcast TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT ''
            );
            INSERT OR IGNORE INTO profile (id) VALUES (1);
            CREATE TABLE IF NOT EXISTS conversation (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS message (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL REFERENCES conversation(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                provider TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL
            );
            """
        )
        # Older databases were created before multi-AI support: add the provider column.
        cols = [r["name"] for r in con.execute("PRAGMA table_info(message)").fetchall()]
        if "provider" not in cols:
            con.execute("ALTER TABLE message ADD COLUMN provider TEXT NOT NULL DEFAULT ''")


def get_profile():
    with _lock, _connect() as con:
        row = con.execute("SELECT * FROM profile WHERE id = 1").fetchone()
        return dict(row) if row else {}


def save_profile(fields):
    allowed = ("name", "income_goal", "workbook", "podcast", "notes")
    values = {k: str(fields.get(k, "") or "").strip()[:2000] for k in allowed}
    with _lock, _connect() as con:
        con.execute(
            "UPDATE profile SET name=?, income_goal=?, workbook=?, podcast=?, notes=? WHERE id=1",
            tuple(values[k] for k in allowed),
        )
    return get_profile()


def list_conversations():
    with _lock, _connect() as con:
        rows = con.execute(
            "SELECT id, title, created_at FROM conversation ORDER BY id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def create_conversation(title="New chat"):
    with _lock, _connect() as con:
        cur = con.execute(
            "INSERT INTO conversation (title, created_at) VALUES (?, ?)",
            (title[:120], time.time()),
        )
        return {"id": cur.lastrowid, "title": title[:120]}


def delete_conversation(cid):
    with _lock, _connect() as con:
        con.execute("DELETE FROM message WHERE conversation_id=?", (cid,))
        cur = con.execute("DELETE FROM conversation WHERE id=?", (cid,))
        return cur.rowcount > 0


def conversation_exists(cid):
    with _lock, _connect() as con:
        return con.execute("SELECT 1 FROM conversation WHERE id=?", (cid,)).fetchone() is not None


def get_messages(cid):
    with _lock, _connect() as con:
        rows = con.execute(
            "SELECT id, role, content, provider, created_at FROM message WHERE conversation_id=? ORDER BY id",
            (cid,),
        ).fetchall()
        return [dict(r) for r in rows]


def add_message(cid, role, content, provider=""):
    with _lock, _connect() as con:
        cur = con.execute(
            "INSERT INTO message (conversation_id, role, content, provider, created_at) VALUES (?, ?, ?, ?, ?)",
            (cid, role, content, provider or "", time.time()),
        )
        return {"id": cur.lastrowid, "role": role, "content": content, "provider": provider or ""}


def set_title_if_default(cid, title):
    with _lock, _connect() as con:
        con.execute(
            "UPDATE conversation SET title=? WHERE id=? AND title='New chat'",
            (title[:60], cid),
        )
