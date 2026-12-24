from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlparse

SERVICE = os.getenv("SERVICE_NAME", "gateway")
PORT = int(os.getenv("PORT", "8080"))
TRACEBACK_URL = os.getenv("TRACEBACK_URL", "http://traceback:8000")
TRACEBACK_API_KEY = os.getenv("TRACEBACK_API_KEY", "")
INVENTORY_URL = os.getenv("INVENTORY_URL", "http://inventory:8080")
PAYMENT_URL = os.getenv("PAYMENT_URL", "http://payment:8080")


def send_event(trace_id: str, kind: str, severity: str, message: str, attributes: dict | None = None) -> None:
    payload = {
        "id": f"{trace_id}:{SERVICE}:{uuid.uuid4().hex[:10]}",
        "service": SERVICE,
        "environment": "hackathon-demo",
        "kind": kind,
        "severity": severity,
        "message": message,
        "trace_id": trace_id,
        "attributes": attributes or {},
    }
    request = urllib.request.Request(
        f"{TRACEBACK_URL}/events",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {TRACEBACK_API_KEY}"},
        method="POST",
    )
    try:
        urllib.request.urlopen(request, timeout=1.5).read()
    except Exception:
        # Service traffic must keep working if observability is unavailable.
        pass


def call_service(url: str, trace_id: str, fault: str = "") -> dict:
    headers = {"X-Trace-Id": trace_id}
    if fault:
        headers["X-Demo-Fault"] = fault
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read())


class Handler(BaseHTTPRequestHandler):
    server_version = "TracebackDemo/1.0"

    def log_message(self, *_args) -> None:
        return

    def respond(self, status: int, data: dict) -> None:
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self.respond(200, {"status": "ok", "service": SERVICE})
            return

        trace_id = self.headers.get("X-Trace-Id") or uuid.uuid4().hex
        started = time.perf_counter()
        fault = parse_qs(parsed.query).get("fault", [""])[0]
        if self.headers.get("X-Demo-Fault"):
            fault = self.headers["X-Demo-Fault"]

        if SERVICE == "gateway" and parsed.path in ("/", "/checkout"):
            try:
                inventory = call_service(f"{INVENTORY_URL}/check", trace_id)
                payment = call_service(f"{PAYMENT_URL}/charge", trace_id, fault)
                status, result = 200, {"status": "confirmed", "inventory": inventory, "payment": payment}
            except (urllib.error.URLError, TimeoutError, ValueError) as exc:
                status, result = 502, {"status": "failed", "error": str(exc), "failed_dependency": "payment" if fault else "downstream"}
            result.update({"trace_id": trace_id, "service": SERVICE})
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            severity = "error" if status >= 500 else ("warning" if elapsed_ms > 500 else "info")
            Thread(target=send_event, args=(trace_id, "request", severity, f"Checkout completed with HTTP {status}", {"http.status_code": status, "latency_ms": elapsed_ms, "fault": fault or None}), daemon=True).start()
            self.respond(status, result)
            return

        if SERVICE == "inventory" and parsed.path == "/check":
            result = {"status": "reserved", "sku": "DEMO-42", "available": 8, "trace_id": trace_id}
            message, severity, status = "Inventory reservation succeeded", "info", 200
        elif SERVICE == "payment" and parsed.path == "/charge":
            if fault == "payment_latency":
                time.sleep(1.2)
            if fault == "payment_error":
                result = {"status": "declined", "trace_id": trace_id}
                message, severity, status = "Payment provider returned simulated 503", "error", 503
            else:
                result = {"status": "authorized", "amount": 42.00, "trace_id": trace_id}
                message, severity, status = ("Payment latency fault injected", "warning", 200) if fault == "payment_latency" else ("Payment authorization succeeded", "info", 200)
        else:
            self.respond(404, {"error": "route not found", "service": SERVICE})
            return

        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        Thread(target=send_event, args=(trace_id, "trace", severity, message, {"latency_ms": elapsed_ms, "http.status_code": status, "upstream_trace_id": trace_id}), daemon=True).start()
        self.respond(status, result)


if __name__ == "__main__":
    print(f"{SERVICE} listening on :{PORT}; telemetry -> {TRACEBACK_URL}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
