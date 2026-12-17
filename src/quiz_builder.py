"""
Interactive timed HTML quiz builder and students.csv record logger.
"""

from __future__ import annotations

import csv
import html
import json
import re
import time
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "quiz_template.html"
QUIZZES_DIR = ROOT_DIR / "quizzes"
CSV_PATH = ROOT_DIR / "students.csv"
CSV_HEADERS = ["timestamp", "student", "topic", "questions", "time_per_question", "status"]


def build_quiz_html(
    quiz_data: dict[str, Any],
    params: dict[str, Any],
    student_name: str = "Student",
) -> Path:
    """Compile validated quiz JSON into a self-contained interactive timed HTML file."""
    QUIZZES_DIR.mkdir(parents=True, exist_ok=True)
    template = TEMPLATE_PATH.read_text(encoding="utf-8")

    title = str(quiz_data.get("title") or "LearnShift Quiz").strip()
    payload = {
        "title": title,
        "student_name": student_name,
        "time_per_question": int(params.get("time_per_question", 30)),
        "focus": str(params.get("focus") or ""),
        "questions": quiz_data["questions"],
    }

    # Prevent closing script tags inside JSON strings from breaking inline HTML script
    safe_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    rendered = template.replace("__QUIZ_TITLE__", html.escape(title)).replace("__QUIZ_JSON__", safe_json)

    slug = re.sub(r"[^a-zA-Z0-9]+", "_", title).strip("_").lower()[:40] or "quiz"
    stamp = time.strftime("%Y%m%d_%H%M%S")
    out_path = QUIZZES_DIR / f"learnshift_{slug}_{stamp}.html"
    out_path.write_text(rendered, encoding="utf-8")
    return out_path


def log_student_record(
    student: str,
    topic: str,
    questions: int,
    time_per_question: int,
    status: str,
) -> dict[str, Any]:
    """Append a non-sensitive quiz activity row into the tracked students.csv file."""
    file_exists = CSV_PATH.exists() and CSV_PATH.stat().st_size > 0
    row = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "student": (student or "Student").strip(),
        "topic": (topic or "General Quiz").strip(),
        "questions": int(questions),
        "time_per_question": int(time_per_question),
        "status": status.strip(),
    }

    with CSV_PATH.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)

    return row


def read_student_records(limit: int = 20) -> list[dict[str, Any]]:
    """Read the most recent student quiz records from students.csv."""
    if not CSV_PATH.exists():
        return []
    with CSV_PATH.open("r", newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    return list(reversed(rows[-limit:]))
