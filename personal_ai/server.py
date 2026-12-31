"""Personal AI coach — small web server (Python standard library only)."""
import json
import mimetypes
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ai  # noqa: E402
import db  # noqa: E402
from prompts import build_system_prompt  # noqa: E402

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
HISTORY_LIMIT = 30


class Handler(BaseHTTPRequestHandler):
    server_version = "PersonalAI/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    # ---- helpers ----
    def _json(self, status, payload):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 1_000_000:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}

    def _static(self, path):
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        if rel.startswith("api/"):
            return False
        full = os.path.realpath(os.path.join(STATIC_DIR, rel))
        if not full.startswith(os.path.realpath(STATIC_DIR) + os.sep) or not os.path.isfile(full):
            full = os.path.join(STATIC_DIR, "index.html")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") or ctype.endswith("javascript") else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)
        return True

    # ---- routes ----
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/health":
            return self._json(200, {"ok": True})
        if path == "/api/status":
            return self._json(200, {"ai_configured": ai.is_configured(), "providers": ai.list_providers()})
        if path == "/api/profile":
            return self._json(200, db.get_profile())
        if path == "/api/conversations":
            return self._json(200, {"conversations": db.list_conversations()})
        m = re.fullmatch(r"/api/conversations/(\d+)/messages", path)
        if m:
            cid = int(m.group(1))
            if not db.conversation_exists(cid):
                return self._json(404, {"error": "Conversation not found"})
            return self._json(200, {"messages": db.get_messages(cid)})
        if path.startswith("/api/"):
            return self._json(404, {"error": "Not found"})
        if not self._static(path):
            self._json(404, {"error": "Not found"})

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        body = self._body()

        if path == "/api/profile":
            return self._json(200, db.save_profile(body))

        if path == "/api/conversations":
            return self._json(201, db.create_conversation(body.get("title") or "New chat"))

        if path == "/api/chat":
            return self._chat(body)

        return self._json(404, {"error": "Not found"})

    def do_DELETE(self):
        path = self.path.split("?", 1)[0]
        m = re.fullmatch(r"/api/conversations/(\d+)", path)
        if m:
            ok = db.delete_conversation(int(m.group(1)))
            return self._json(200 if ok else 404, {"deleted": ok})
        return self._json(404, {"error": "Not found"})

    def _chat(self, body):
        text = str(body.get("message") or "").strip()
        if not text:
            return self._json(400, {"error": "Type a message first."})
        cid = body.get("conversation_id")
        if cid is None:
            cid = db.create_conversation("New chat")["id"]
        elif not db.conversation_exists(int(cid)):
            return self._json(404, {"error": "Conversation not found"})
        cid = int(cid)

        db.add_message(cid, "user", text[:8000])
        db.set_title_if_default(cid, text[:60])

        history = db.get_messages(cid)[-HISTORY_LIMIT:]
        messages = [
            {"role": m["role"], "content": m["content"]}
            for m in history if m["role"] in ("user", "assistant")
        ]

        # Every AI gets the same profile, projects and conversation history.
        provider = str(body.get("provider") or "").strip()
        if not provider:
            provider = next((p["id"] for p in ai.list_providers() if p["configured"]), "openai")

        try:
            reply = ai.chat(provider, build_system_prompt(db.get_profile()), messages)
        except ai.AIError as e:
            return self._json(502, {"error": str(e), "conversation_id": cid})

        db.add_message(cid, "assistant", reply, provider)
        return self._json(200, {"conversation_id": cid, "reply": reply, "provider": provider})


def main():
    db.init()
    port = int(os.environ.get("PORT", "3000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"personal_ai listening on 0.0.0.0:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
