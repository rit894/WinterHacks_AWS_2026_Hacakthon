"""Loopback HTTP adapter for fictional users. No tokens or cloud authentication."""
import argparse
import os
import socket
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from backend.app import database
from backend.app.handler import error_response, handler
from scripts.setup_local_db import local_store, validate_local


HOST = "127.0.0.1"
ORIGIN = "http://localhost:5173"
METHODS = ("GET", "POST", "PATCH", "OPTIONS")
HEADERS = ("Authorization", "Content-Type", "Idempotency-Key", "X-Demo-User")
USERS = {
    "demo-coordinator": ("demo-coordinator", "coordinator"),
    "demo-volunteer-1": ("demo-v1", "volunteer"),
    "demo-volunteer-2": ("demo-v2", "volunteer"),
    "demo-manager-a": ("demo-manager-A", "shelter_manager"),
    "demo-manager-b": ("demo-manager-B", "shelter_manager"),
}
PORT = 3000
ENDPOINT = "http://127.0.0.1:8000"
TABLE = "warmroute-demo-local"


class DemoHTTP(ThreadingHTTPServer):
    daemon_threads = False
    allow_reuse_address = False

    def server_bind(self):
        if self.server_address[0] != HOST:
            raise ValueError("Only 127.0.0.1 is allowed")
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        # Never log a traceback or request data, even on a broken connection.
        pass


class Gateway(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def send_error(self, code, message=None, explain=None):
        if code == 501:
            self.reply(error_response(405, "method_not_allowed", "Method not allowed."))
        else:
            self.reply(error_response(code, "invalid_request", "Invalid HTTP request."))

    def reply(self, response):
        body = response["body"].encode("utf-8")
        self.send_response(response["statusCode"])
        for name, value in response["headers"].items():
            self.send_header(name, value)
        if hasattr(self, "headers") and self.headers.get_all("Origin") == [ORIGIN]:
            self.send_header("Access-Control-Allow-Origin", ORIGIN)
            self.send_header("Access-Control-Allow-Headers", ", ".join(HEADERS))
            self.send_header("Access-Control-Allow-Methods", ", ".join(METHODS))
        self.send_header("Vary", "Origin")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def dispatch(self):
        origins = self.headers.get_all("Origin", [])
        denied = error_response(403, "forbidden", "Permission denied.")
        if origins and origins != [ORIGIN]:
            return denied
        if self.command == "OPTIONS":
            methods = self.headers.get_all("Access-Control-Request-Method", [])
            requested = {h.strip().lower() for line in self.headers.get_all("Access-Control-Request-Headers", [])
                         for h in line.split(",")}
            if (not origins or len(methods) != 1 or methods[0] not in METHODS
                    or not requested.issubset({h.lower() for h in HEADERS})):
                return denied
            return {"statusCode": 204, "headers": {}, "body": ""}
        users = self.headers.get_all("X-Demo-User", [])
        if len(users) != 1 or users[0] not in USERS:
            return error_response(401, "unauthorized", "Unknown or missing demo user.")
        subject, role = USERS[users[0]]
        lengths = self.headers.get_all("Content-Length", ["0"])
        keys = self.headers.get_all("Idempotency-Key", [])
        if len(lengths) != 1 or not lengths[0].isdecimal() or len(keys) > 1 or "Transfer-Encoding" in self.headers:
            raise ValueError
        size = int(lengths[0])
        if size > 1024 * 1024:
            raise ValueError
        data = self.rfile.read(size)
        if len(data) != size:
            raise ValueError
        url = urlsplit(self.path)
        claims = {"sub": subject, "cognito:groups": [role], "token_use": "access"}
        event = {"version": "2.0", "rawPath": url.path, "rawQueryString": url.query,
                 "headers": {"idempotency-key": keys[0]} if keys else {},
                 "body": data.decode("utf-8") if data else None, "isBase64Encoded": False,
                 "requestContext": {"http": {"method": self.command, "path": url.path},
                                    "authorizer": {"jwt": {"claims": claims}}}}
        return handler(event, None)

    def serve(self):
        try:
            response = self.dispatch()
        except (ValueError, TimeoutError):
            response = error_response(400, "invalid_request", "Invalid request.")
        except Exception:
            response = error_response(503, "unavailable", "Local API unavailable.")
        self.reply(response)

    do_GET = do_POST = do_PATCH = do_OPTIONS = serve


@contextmanager
def server(endpoint, table=TABLE, host=HOST, port=PORT):
    if os.getenv("WARMROUTE_LOCAL") != "1" or host != HOST:
        raise ValueError("Require WARMROUTE_LOCAL=1 and 127.0.0.1")
    endpoint = validate_local(endpoint, table)
    store = local_store(endpoint, table)
    original = database.default_store
    try:
        # The Lambda imports this provider in both dispatch and authorization.
        # Scope the override to one server in its own local process.
        with DemoHTTP((host, port), Gateway) as http:
            database.default_store = lambda: store
            yield http
    finally:
        database.default_store = original
        store.client.close()


def announce(http):
    print(f"WarmRoute http://{HOST}:{http.server_port} (local Cognito simulation)", flush=True)
    print("X-Demo-User:", ", ".join(USERS), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--endpoint", default=ENDPOINT)
    parser.add_argument("--table", default=TABLE)
    args = parser.parse_args()
    try:
        with server(**vars(args)) as api:
            announce(api)
            api.serve_forever()
    except (ValueError, OSError):
        parser.error("Check local mode, loopback addresses and ports.")
    except KeyboardInterrupt:
        pass
