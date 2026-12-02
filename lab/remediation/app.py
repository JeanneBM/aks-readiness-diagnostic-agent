"""Two real HTTP services for the bounded remediation lab; standard library only."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

ROLE = os.environ.get("ROLE", "client")
PORT = 8080 if ROLE == "client" else 8081


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, body = 200, {"status": "alive"}
        if self.path not in ("/live", "/health"):
            if ROLE == "inventory":
                if os.environ.get("FAIL_MODE") == "schema_mismatch":
                    status, body = 503, {"error": "schema_mismatch", "current": 39, "required": 42}
                    print("Inventory schema revision 39 differs from required 42; automatic migration is disabled", flush=True)
                else:
                    body = {"value": 42}
            else:
                try:
                    with urlopen("http://inventory:8081/value", timeout=1) as response:
                        body = json.loads(response.read(4096))
                    if body.get("value") != 42:
                        raise ValueError("Unexpected inventory response")
                except HTTPError as error:
                    status, body = 503, {"error": "dependency_http_error", "status": error.code}
                    print(f"Inventory request returned HTTP {error.code}; inspect inventory service and application", flush=True)
                except (URLError, TimeoutError, OSError, ValueError):
                    status, body = 503, {"error": "dependency_connection_failed"}
                    print("Cannot reach inventory Service at inventory:8081; readiness and business operation fail", flush=True)
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    print(f"{ROLE} listening on 0.0.0.0:{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
