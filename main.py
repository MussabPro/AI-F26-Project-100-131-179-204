"""
LearnShift entry point: runs the live Flask dashboard and Gmail quiz agent loop.

Usage:
    python main.py                  # Start live dashboard + continuous Gmail polling
    python main.py --demo           # Run local sample PDF demo + keep dashboard open
    python main.py --demo --once    # Run local sample PDF demo once and exit
    python main.py --once           # Poll Gmail inbox once and exit
"""

from __future__ import annotations

import argparse
import os
import threading
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

from src.dashboard import TEST_DATA_DIR, create_app, tracker
from src.gmail_service import (
    extract_pdf_text,
    fetch_quiz_emails,
    get_gmail_service,
    mark_email_processed,
    send_error_reply,
    send_quiz_reply,
)
from src.param_parser import parse_email_parameters
from src.quiz_builder import build_quiz_html, log_student_record
from src.quiz_generator import generate_quiz

_pipeline_lock = threading.Lock()


def process_email_item(
    email_item: dict[str, Any],
    service: Any = None,
    is_demo: bool = False,
) -> Path | None:
    """Execute the full Perceive -> Decide -> Act pipeline for one incoming email."""
    with _pipeline_lock:
        student = email_item.get("student_name", "Student")
        pdf_path: Path | None = email_item.get("pdf_path")
        pdf_name = pdf_path.name if pdf_path else "None"

        tracker.set_stage(
            "received",
            student=student,
            sender_email=email_item.get("sender_email", ""),
            pdf_name=pdf_name,
            quiz_file="",
            provider="pending",
            last_result="running",
        )
        tracker.log(f"Email received from {student} | Subject: '{email_item.get('subject')}'")

        # 1. Validate PDF & extract text + parse parameters
        tracker.set_stage("extracting")
        ok, pdf_text, err_reason = extract_pdf_text(pdf_path)
        params = parse_email_parameters(email_item.get("body", ""))
        tracker.set_stage(
            "extracting",
            questions=params["total_questions"],
            time_per_question=params["time_per_question"],
        )

        if not ok:
            tracker.log(f"PDF validation failed for {student}: {err_reason}", "error")
            if service is not None and not is_demo:
                tracker.set_stage("replying")
                send_error_reply(service, email_item, err_reason)
                mark_email_processed(email_item["id"])
                tracker.log("Sent helpful PDF error instructions back to sender.")
            log_student_record(
                student=student,
                topic="Invalid or Missing PDF",
                questions=params["total_questions"],
                time_per_question=params["time_per_question"],
                status="error_no_pdf",
            )
            tracker.set_stage("waiting", last_result="error_no_pdf")
            return None

        mode_note = "defaults applied" if params["used_defaults"] else "custom settings"
        tracker.log(
            f"Extracted {len(pdf_text)} chars from {pdf_name} "
            f"({params['total_questions']} Qs, {params['time_per_question']}s, {mode_note})."
        )

        # 2. Generate quiz JSON (OpenRouter free model -> timeout failsafe to local Ollama llama3.2)
        tracker.set_stage("generating")
        try:
            quiz_data = generate_quiz(
                pdf_text,
                params,
                allow_offline_fallback=is_demo,
                on_status=lambda msg: tracker.log(msg),
            )
        except Exception as exc:
            tracker.log(f"Quiz generation failed: {exc}", "error")
            log_student_record(
                student=student,
                topic=pdf_name,
                questions=params["total_questions"],
                time_per_question=params["time_per_question"],
                status="error_llm",
            )
            tracker.set_stage("waiting", last_result="error_llm")
            return None

        model_used = quiz_data.get("model_used", "openrouter/free")
        provider = quiz_data.get("provider", "openrouter")
        tracker.set_stage("generating", model=model_used, provider=provider, topic=quiz_data["title"])
        tracker.log(f"Generated '{quiz_data['title']}' ({len(quiz_data['questions'])} Qs) via {model_used}.", "success")

        # 3. Compile interactive HTML quiz and log CSV
        tracker.set_stage("building")
        html_path = build_quiz_html(quiz_data, params, student_name=student)
        tracker.set_stage("building", quiz_file=html_path.name)
        tracker.log(f"Compiled interactive HTML quiz: quizzes/{html_path.name}")

        # 4. Send Gmail reply with HTML attachment
        tracker.set_stage("replying")
        status_label = "demo_generated"
        if service is not None and not is_demo:
            send_quiz_reply(service, email_item, html_path, quiz_data["title"], params)
            mark_email_processed(email_item["id"])
            status_label = "sent"
            tracker.log(f"Sent email reply with quiz attachment to {email_item['sender_email']}.", "success")

        log_student_record(
            student=student,
            topic=quiz_data["title"],
            questions=len(quiz_data["questions"]),
            time_per_question=params["time_per_question"],
            status=status_label,
        )
        tracker.log("Logged quiz record to students.csv.", "success")
        tracker.set_stage("waiting", last_result=status_label)
        return html_path


def run_demo_pipeline(pdf_name: str | None = None) -> Path | None:
    """Trigger the full pipeline locally using a sample PDF from test_data/."""
    pdfs = sorted(TEST_DATA_DIR.glob("*.pdf")) if TEST_DATA_DIR.exists() else []
    if not pdfs:
        tracker.log("No sample PDFs found in test_data/.", "error")
        return None

    chosen = next((p for p in pdfs if p.name == pdf_name), pdfs[0])
    sample_email = {
        "id": f"demo-{int(time.time())}",
        "student_name": "Demo Student",
        "sender_email": "demo.student@example.edu",
        "subject": os.getenv("TRIGGER_SUBJECT", "LearnShift Quiz"),
        "body": "Questions: 5\nTime: 25\nTopic: Core concepts and definitions from the lecture notes",
        "pdf_path": chosen,
    }
    return process_email_item(sample_email, service=None, is_demo=True)


def poll_gmail_loop(run_once: bool = False) -> None:
    """Authenticate with Gmail and poll for unread trigger-subject emails."""
    interval = max(5, int(os.getenv("POLL_INTERVAL_SECONDS", "20")))
    trigger = os.getenv("TRIGGER_SUBJECT", "LearnShift Quiz")

    try:
        service = get_gmail_service()
        tracker.set_gmail_ready(True)
        tracker.log(f"Connected to Gmail API. Polling every {interval}s for subject '{trigger}'.", "success")
    except Exception as exc:
        tracker.set_gmail_ready(False)
        tracker.log(f"Gmail OAuth not active ({exc}). Use 'Execute Test' or add credentials.json.", "error")
        return

    while True:
        try:
            emails = fetch_quiz_emails(service, trigger_subject=trigger)
            for item in emails:
                process_email_item(item, service=service, is_demo=False)
        except Exception as exc:
            tracker.log(f"Gmail polling error: {exc}", "error")

        tracker.mark_poll_cycle(interval)
        if run_once:
            break
        time.sleep(interval)


def main() -> None:
    parser = argparse.ArgumentParser(description="LearnShift — Email-Driven Interactive Quiz Agent")
    parser.add_argument("--demo", action="store_true", help="Run a local sample PDF through the full pipeline")
    parser.add_argument("--once", action="store_true", help="Process once and exit without running Flask server")
    args = parser.parse_args()

    tracker.demo_handler = run_demo_pipeline

    if args.once:
        if args.demo:
            run_demo_pipeline()
        else:
            poll_gmail_loop(run_once=True)
        return

    if args.demo:
        threading.Thread(target=run_demo_pipeline, daemon=True).start()

    threading.Thread(target=poll_gmail_loop, kwargs={"run_once": False}, daemon=True).start()

    host = os.getenv("FLASK_HOST", "127.0.0.1")
    port = int(os.getenv("FLASK_PORT", "5050"))
    tracker.log(f"Live dashboard running at http://{host}:{port}")
    app = create_app()
    app.run(host=host, port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
