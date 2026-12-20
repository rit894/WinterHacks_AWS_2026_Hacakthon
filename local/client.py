"""HTTP client for the loopback demonstration only."""
from http.client import HTTPConnection
import json


def request(port, actor, method, path, body=None, headers=None):
    connection = HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        data = json.dumps(body) if body is not None else None
        connection.request(method, path, body=data, headers={
            **(headers or {}), "Content-Type": "application/json",
            "X-Demo-User": "demo-" + actor.lower(),
        })
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()
