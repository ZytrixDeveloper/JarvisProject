"""A stand-in for Ollama: answers /api/chat with whatever the test prepared."""
import http.server
import json
import threading
import time


class FakeOllama:
    """replies: list of str, {"tool": name, "args": {...}}, a list of those (one turn), or a callable(request)."""

    def __init__(self, *replies, delay=0.0):
        self.replies, self.requests, self.delay = list(replies), [], delay
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _json(self, data):
                body = json.dumps(data).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._json({"models": [{"model": "qwen3-vl:4b-instruct", "name": "qwen3-vl:4b-instruct"}]})

            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path != "/api/chat":
                    return self._json({"model": req.get("model"), "response": "", "done": True})
                outer.requests.append(req)
                reply = outer.replies.pop(0) if outer.replies else "Done, sir."
                if callable(reply):
                    reply = reply(req)
                text, calls = "", []
                for r in reply if isinstance(reply, list) else [reply]:
                    if isinstance(r, dict) and "tool" in r:
                        calls.append({"function": {"name": r["tool"], "arguments": r.get("args", {})}})
                    else:
                        text += r if isinstance(r, str) else json.dumps(r)
                if not req.get("stream"):
                    return self._json({"model": "x", "message": {"role": "assistant", "content": text}, "done": True})
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                chunks = [{"role": "assistant", "content": w} for w in text.replace(" ", " \0").split("\0") if w]
                if calls:
                    chunks.append({"role": "assistant", "content": "", "tool_calls": calls})
                try:
                    for c in chunks:
                        self.wfile.write(json.dumps({"model": "x", "message": c, "done": False}).encode() + b"\n")
                        self.wfile.flush()
                        time.sleep(outer.delay)
                    self.wfile.write(json.dumps({"model": "x", "message": {"role": "assistant", "content": ""}, "done": True}).encode() + b"\n")
                except OSError:
                    pass  # Jarvis hung up: the request was cancelled

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
