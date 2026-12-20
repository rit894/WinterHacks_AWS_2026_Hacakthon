"""Local read-only planner transport. Excluded from the SAM package."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread

from local.local_api import HOST, ORIGIN


class Preview(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def reply(self, status, data=b"{}"):
        self.send_response(status)
        if self.headers.get_all("Origin") == [ORIGIN]:
            self.send_header("Access-Control-Allow-Origin", ORIGIN)
            self.send_header("Access-Control-Allow-Methods", "POST")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        if (self.path != "/redistribute" or self.headers.get_all("Origin") != [ORIGIN]
                or self.headers.get("Access-Control-Request-Method") != "POST"):
            return self.reply(403)
        self.reply(204, b"")

    def do_POST(self):
        if self.headers.get_all("Origin") != [ORIGIN]:
            return self.reply(403)
        if self.path != "/redistribute":
            return self.reply(404)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if (not 0 < size <= 4 * 1024 * 1024 or self.headers.get_content_type() != "application/json"
                    or self.headers.get("Transfer-Encoding")):
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict) or set(data) != {"board", "assignmentId"}:
                raise ValueError
            aid = data["assignmentId"]
            if not isinstance(aid, str) or not aid or len(aid) > 256 or not isinstance(data["board"], dict):
                raise ValueError
            result = subprocess.run(
                [sys.executable, "-B", "-m", "backend.algorithms.cli", "redistribute",
                 "--board", "-", "--assignment=" + aid],
                cwd=Path(__file__).resolve().parents[1],
                input=json.dumps(data["board"], allow_nan=False).encode("ascii"),
                capture_output=True, timeout=10,
            )
            if result.returncode in (0, 2) and result.stdout:
                return self.reply(200, result.stdout)
        except (ValueError, RecursionError):
            pass
        except (OSError, subprocess.TimeoutExpired):
            return self.reply(503, b'{"message":"Planner unavailable."}')
        self.reply(400, b'{"message":"Invalid snapshot. Refresh the board and retry."}')


@contextmanager
def preview(port=3001):
    if os.environ.get("WARMROUTE_LOCAL") != "1":
        raise ValueError("Local mode required")
    with HTTPServer((HOST, port), Preview) as http:
        thread = Thread(target=http.serve_forever, args=(0.1,), daemon=True)
        thread.start()
        try:
            yield http
        finally:
            http.shutdown()
            thread.join()
