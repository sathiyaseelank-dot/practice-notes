"""Practice notes app: Python standard library only."""
import json
import os
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).parent


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute(
        "CREATE TABLE IF NOT EXISTS notes ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "text TEXT NOT NULL, "
        "pinned INTEGER NOT NULL DEFAULT 0)"
    )
    columns = {row["name"] for row in db.execute("PRAGMA table_info(notes)")}
    if "pinned" not in columns:
        db.execute("ALTER TABLE notes ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
    return db


def serialize_note(row):
    return {"id": row["id"], "text": row["text"], "pinned": bool(row["pinned"])}


def make_handler(db_path):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, body, content_type="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/":
                page = (ROOT / "static" / "index.html").read_bytes()
                self.reply(200, page, "text/html; charset=utf-8")
            elif self.path == "/api/notes":
                db = connect(db_path)
                rows = db.execute(
                    "SELECT id, text, pinned FROM notes ORDER BY pinned DESC, id DESC"
                ).fetchall()
                db.close()
                self.reply(200, [serialize_note(row) for row in rows])
            else:
                self.reply(404, {"error": "Not found"})

        def do_POST(self):
            if self.path != "/api/notes":
                self.reply(404, {"error": "Not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                text = json.loads(self.rfile.read(length))["text"].strip()
            except (ValueError, KeyError, TypeError, AttributeError):
                self.reply(400, {"error": "Send JSON with a text value"})
                return
            if not text:
                self.reply(400, {"error": "Text is required"})
                return
            db = connect(db_path)
            with db:
                note_id = db.execute("INSERT INTO notes (text) VALUES (?)", (text,)).lastrowid
            db.close()
            self.reply(201, {"id": note_id, "text": text, "pinned": False})

        def do_PATCH(self):
            prefix = "/api/notes/"
            if not self.path.startswith(prefix):
                self.reply(404, {"error": "Not found"})
                return
            try:
                note_id = int(self.path[len(prefix):])
            except ValueError:
                self.reply(404, {"error": "Not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length))
                pinned = payload["pinned"]
                if not isinstance(pinned, bool):
                    raise TypeError
            except (ValueError, KeyError, TypeError):
                self.reply(400, {"error": "Send JSON with a pinned boolean"})
                return
            db = connect(db_path)
            row = None
            with db:
                cursor = db.execute(
                    "UPDATE notes SET pinned = ? WHERE id = ?",
                    (1 if pinned else 0, note_id),
                )
                if cursor.rowcount > 0:
                    row = db.execute(
                        "SELECT id, text, pinned FROM notes WHERE id = ?", (note_id,)
                    ).fetchone()
            db.close()
            if row is None:
                self.reply(404, {"error": "Not found"})
                return
            self.reply(200, serialize_note(row))

        def log_message(self, *args):
            pass

    return Handler


def make_server(db_path, port=0):
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(db_path))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    server = make_server(os.environ.get("NOTES_DB", str(ROOT / "notes.db")), port)
    print(f"Notes running at http://127.0.0.1:{port}")
    server.serve_forever()
