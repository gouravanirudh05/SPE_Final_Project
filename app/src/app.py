"""zt-app: a tiny Flask service whose UI change is visible on refresh."""

import os
import re
import socket
import time
import uuid
from pathlib import Path

from flask import Flask, Response, g, jsonify, render_template, request

from logging_conf import configure_logging

APP_VERSION = os.environ.get("APP_VERSION", "dev")
LOAD_MAX_MS = 1000  # hard cap so /load cannot be used to self-DoS
TEMPLATE_DIR = Path(__file__).parent / "templates"
_BANNER_RE = re.compile(r'<h1 id="banner">(.*?)</h1>', re.S)


def read_banner() -> str:
    """The banner lives in templates/index.html so a one-line commit changes the UI."""
    html = (TEMPLATE_DIR / "index.html").read_text(encoding="utf-8")
    match = _BANNER_RE.search(html)
    return match.group(1).strip() if match else ""


def create_app() -> Flask:
    app = Flask(__name__, template_folder=str(TEMPLATE_DIR))
    log = configure_logging(APP_VERSION)
    banner = read_banner()
    hostname = socket.gethostname()

    @app.before_request
    def _start_timer() -> None:
        g.start = time.perf_counter()
        g.request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]

    @app.after_request
    def _log_request(response: Response) -> Response:
        latency_ms = round((time.perf_counter() - g.start) * 1000, 2)
        response.headers["X-Request-ID"] = g.request_id
        log.info(
            "request",
            extra={
                "method": request.method,
                "path": request.path,
                "status": response.status_code,
                "latency_ms": latency_ms,
                "request_id": g.request_id,
            },
        )
        return response

    @app.get("/")
    def index() -> str:
        return render_template("index.html", version=APP_VERSION, hostname=hostname)

    @app.get("/version")
    def version() -> Response:
        return jsonify(version=APP_VERSION, banner=banner)

    @app.get("/healthz")
    def healthz() -> tuple[str, int]:
        return "ok", 200

    @app.post("/api/echo")
    def echo() -> tuple[Response, int]:
        payload = request.get_json(silent=True)
        if payload is None:
            return jsonify(error="expected a JSON body"), 400
        return jsonify(echo=payload), 200

    @app.get("/load")
    def load() -> Response:
        try:
            ms = int(request.args.get("ms", "200"))
        except ValueError:
            ms = 200
        ms = max(0, min(ms, LOAD_MAX_MS))
        deadline = time.perf_counter() + ms / 1000
        n = 0
        while time.perf_counter() < deadline:
            n += 1
        return jsonify(burned_ms=ms, iterations=n)

    return app


app = create_app()
