"""
Email body parameter parser with safe default quiz settings.
"""

from __future__ import annotations

import os
import re
from typing import Any


def parse_email_parameters(email_body: str) -> dict[str, Any]:
    """Parse question count, timer seconds, and focus instructions with safe defaults."""
    default_q = int(os.getenv("DEFAULT_QUESTIONS", "10"))
    default_t = int(os.getenv("DEFAULT_TIME_PER_QUESTION", "30"))

    body = (email_body or "").strip()
    total_questions: int | None = None
    time_per_question: int | None = None
    focus_lines: list[str] = []

    q_match = re.search(
        r"(?:total_questions|questions|count)\s*[:=-]\s*(\d+)|(\d+)\s*(?:questions|mcqs)\b",
        body,
        flags=re.IGNORECASE,
    )
    if q_match:
        val = int(q_match.group(1) or q_match.group(2))
        if 1 <= val <= 25:
            total_questions = val

    t_match = re.search(
        r"(?:time_per_question|time|timer|seconds)\s*[:=-]\s*(\d+)|(\d+)\s*(?:seconds|secs|s)\s*(?:per\s*question|each)?\b",
        body,
        flags=re.IGNORECASE,
    )
    if t_match:
        val = int(t_match.group(1) or t_match.group(2))
        if 10 <= val <= 180:
            time_per_question = val

    topic_match = re.search(r"(?:topic|focus|instructions?)\s*[:=-]\s*(.+)", body, flags=re.IGNORECASE)
    if topic_match:
        focus = topic_match.group(1).strip()
    else:
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if re.match(
                r"^(?:total_questions|questions|count|time_per_question|time|timer|seconds)\s*[:=-]",
                stripped,
                re.I,
            ):
                continue
            focus_lines.append(stripped)
        focus = " ".join(focus_lines)[:300].strip()

    used_defaults = (total_questions is None) or (time_per_question is None)
    return {
        "total_questions": total_questions if total_questions is not None else default_q,
        "time_per_question": time_per_question if time_per_question is not None else default_t,
        "focus": focus,
        "used_defaults": used_defaults,
    }
