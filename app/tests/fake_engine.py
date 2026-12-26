"""A stand-in for the AI engine: answers /v1/chat/completions with whatever the test prepared."""
import http.server
import json
import threading
import time


class FakeEngine:
    """replies: str (what he says), {"tool": name, "args": {...}} (what he chooses) or a callable(request).
    When the engine is asked for a choice and a str comes next, "no_tool_needed" is chosen."""

    def __init__(self, *replies, delay=0.0):
        self.replies, self.requests, self.delay, self.hung_up = list(replies), [], delay, False
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _json(self, data, code=200):
                body = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._json({"status": "ok"})

            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if not self.headers.get("Authorization", "").startswith("Bearer "):
                    return self._json({"error": {"message": "Invalid API Key"}}, 401)
                if req.get("max_tokens") == 1:  # warming up
                    reply = "x"
                else:
                    outer.requests.append(req)
                    choosing = "anyOf" in json.dumps(req.get("response_format", ""))
                    if choosing and (not outer.replies or isinstance(outer.replies[0], str)) and outer.replies[:1] != ["CUT OFF"]:
                        reply = {"tool": "no_tool_needed", "args": {}}
                    else:
                        reply = outer.replies.pop(0) if outer.replies else "Done, sir."
                if callable(reply):
                    reply = reply(req)
                if isinstance(reply, dict) and "tool" in reply:
                    reply = {"user_wants": "x", "args": {}, "then": "another_tool", **reply}
                text = reply if isinstance(reply, str) else json.dumps(reply)
                if not req.get("stream"):
                    return self._json({"choices": [{"message": {"role": "assistant", "content": text}}]})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                deltas = [{"content": w} for w in text.replace(" ", " \0").split("\0") if w]
                try:
                    for d in deltas:
                        self.wfile.write(b"data: " + json.dumps({"choices": [{"index": 0, "delta": d}]}).encode() + b"\n\n")
                        self.wfile.flush()
                        time.sleep(outer.delay)
                    self.wfile.write(b"data: [DONE]\n\n")
                except OSError:
                    outer.hung_up = True  # Jarvis cancelled the request

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
