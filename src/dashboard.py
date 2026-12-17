"""
Local Flask web server displaying n8n-style workflow node states, polling timer, and CSV records.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

from flask import Flask, abort, jsonify, request, send_file

from src.quiz_builder import QUIZZES_DIR, read_student_records

ROOT_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "dashboard.html"
TEST_DATA_DIR = ROOT_DIR / "test_data"

STAGE_LABELS = {
    "waiting": "Polling Gmail Inbox",
    "received": "Email Triggered",
    "extracting": "Extracting PDF & Settings",
    "generating": "Running AI Quiz Model",
    "building": "Building HTML Quiz & CSV",
    "replying": "Sending Gmail Reply",
}


class WorkflowTracker:
    """Thread-safe live status, polling timer, and instant log store for the Flask canvas."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.demo_handler: Callable[[str | None], None] | None = None
        self.state: dict[str, Any] = {
            "stage": "waiting",
            "stage_label": STAGE_LABELS["waiting"],
            "gmail_ready": False,
            "poll_interval": int(os.getenv("POLL_INTERVAL_SECONDS", "20")),
            "next_poll_at": 0.0,
            "last_poll_time": "—",
            "active_job": {},
            "logs": [],
        }

    def set_stage(self, stage: str, **job_updates: Any) -> None:
        with self._lock:
            self.state["stage"] = stage
            self.state["stage_label"] = STAGE_LABELS.get(stage, stage)
            if job_updates:
                self.state["active_job"].update(job_updates)

    def set_gmail_ready(self, ready: bool) -> None:
        with self._lock:
            self.state["gmail_ready"] = ready

    def mark_poll_cycle(self, interval_seconds: int) -> None:
        now = time.time()
        with self._lock:
            self.state["poll_interval"] = interval_seconds
            self.state["last_poll_time"] = time.strftime("%H:%M:%S")
            self.state["next_poll_at"] = now + interval_seconds

    def log(self, message: str, level: str = "info") -> None:
        stamp = time.strftime("%H:%M:%S")
        print(f"[{stamp}] [{level.upper()}] {message}", flush=True)
        with self._lock:
            self.state["logs"].append({"time": stamp, "level": level, "message": message})
            self.state["logs"] = self.state["logs"][-80:]

    def snapshot(self) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            next_at = float(self.state["next_poll_at"] or 0.0)
            remaining = max(0, int(round(next_at - now))) if next_at > now else 0
            return {
                "stage": self.state["stage"],
                "stage_label": self.state["stage_label"],
                "gmail_ready": self.state["gmail_ready"],
                "trigger_subject": os.getenv("TRIGGER_SUBJECT", "LearnShift Quiz"),
                "poll_interval": int(os.getenv("POLL_INTERVAL_SECONDS", "20")),
                "seconds_until_next_poll": remaining,
                "last_poll_time": self.state["last_poll_time"],
                "primary_model": os.getenv("OPENROUTER_MODEL", "openrouter/free"),
                "failsafe_model": f"ollama/{os.getenv('OLLAMA_MODEL', 'llama3.2')}",
                "timeout_seconds": int(float(os.getenv("OPENROUTER_TIMEOUT_SECONDS", "20"))),
                "active_job": dict(self.state["active_job"]),
                "logs": list(self.state["logs"]),
            }


tracker = WorkflowTracker()


def create_app() -> Flask:
    app = Flask(__name__)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)

    @app.get("/")
    def home() -> Any:
        return send_file(TEMPLATE_PATH)

    @app.get("/api/status")
    def api_status() -> Any:
        pdfs = sorted(p.name for p in TEST_DATA_DIR.glob("*.pdf")) if TEST_DATA_DIR.exists() else []
        return jsonify(
            {
                "state": tracker.snapshot(),
                "records": read_student_records(limit=25),
                "sample_pdfs": pdfs,
            }
        )

    @app.post("/api/demo")
    def api_demo() -> Any:
        if tracker.demo_handler is None:
            return jsonify({"ok": False, "error": "Demo handler not registered."}), 503
        body = request.get_json(silent=True) or {}
        pdf_name = body.get("pdf_name")
        threading.Thread(target=tracker.demo_handler, args=(pdf_name,), daemon=True).start()
        return jsonify({"ok": True})

    @app.get("/quizzes/<path:filename>")
    def serve_quiz(filename: str) -> Any:
        safe_path = (QUIZZES_DIR / Path(filename).name).resolve()
        if not safe_path.exists() or safe_path.parent != QUIZZES_DIR.resolve():
            abort(404)
        return send_file(safe_path)

    return app
