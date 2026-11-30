"""A local stand-in for the OpenAI auth server (fake tokens only)."""
from __future__ import annotations

import base64
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs


def make_jwt(exp: float, account: str = "acct-1", plan: str = "plus") -> str:
    def enc(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    claims = {"exp": exp, "https://api.openai.com/auth": {"chatgpt_account_id": account, "chatgpt_plan_type": plan}}
    return f"{enc({'alg': 'none'})}.{enc(claims)}.sig"


class FakeAuth:
    def __init__(self) -> None:
        self.usercode_status = 200
        self.poll_answers: list[int] = [200]
        self.refresh_status = 200
        self.refresh_delay = 0.0
        self.requests: list[tuple[str, dict]] = []
        self.refresh_count = 0
        self._n = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
                if "json" in self.headers.get("Content-Type", ""):
                    body = json.loads(raw)
                else:
                    body = {k: v[0] for k, v in parse_qs(raw).items()}
                status, answer = outer.handle(self.path, body)
                data = json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def handle(self, path: str, body: dict) -> tuple[int, dict]:
        self.requests.append((path, body))
        if path == "/api/accounts/deviceauth/usercode":
            if self.usercode_status != 200:
                return self.usercode_status, {}
            return 200, {"device_auth_id": "dev-1", "user_code": "ABCD-1234", "interval": "1"}
        if path == "/api/accounts/deviceauth/token":
            status = self.poll_answers.pop(0) if len(self.poll_answers) > 1 else self.poll_answers[0]
            if status != 200:
                return status, {}
            return 200, {"authorization_code": "code-1", "code_verifier": "verifier-1"}
        if path == "/oauth/token":
            if body.get("grant_type") == "authorization_code":
                return 200, {"access_token": make_jwt(time.time() + 3600), "refresh_token": "refresh-0"}
            time.sleep(self.refresh_delay)
            self.refresh_count += 1
            if self.refresh_status != 200:
                return self.refresh_status, {}
            self._n += 1
            return 200, {"access_token": make_jwt(time.time() + 3600, account="acct-1"), "refresh_token": f"refresh-{self._n}"}
        return 404, {}
