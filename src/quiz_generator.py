"""
OpenRouter free-model quiz generator with strict timeout failsafe to local Ollama (llama3.2).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Callable

from openai import OpenAI

from src.param_parser import parse_email_parameters

__all__ = [
    "SYSTEM_PROMPT",
    "assert_free_model",
    "call_ollama_quiz",
    "generate_quiz",
    "parse_email_parameters",
    "validate_quiz_json",
]

SYSTEM_PROMPT = """You are LearnShift, an academic quiz generator for university students.
Create clear, accurate multiple-choice questions strictly based on the provided PDF lecture notes.
Return ONLY valid JSON (no markdown fences or extra commentary) with this exact schema:
{
  "title": "Concise Quiz Topic Title",
  "questions": [
    {
      "question": "Clear question text?",
      "options": ["Choice A", "Choice B", "Choice C", "Choice D"],
      "correct_index": 0,
      "explanation": "Brief explanation referencing the lecture concept."
    }
  ]
}
Rules:
- Each question MUST have exactly 4 distinct options.
- "correct_index" MUST be an integer from 0 to 3 pointing to the right option.
- Match the requested number of questions and focus instructions if provided.
"""


def assert_free_model(model_name: str) -> str:
    """Hard safety lock: block any paid cloud model so no charges can ever occur."""
    cleaned = (model_name or "").strip()
    if cleaned != "openrouter/free" and not cleaned.endswith(":free"):
        raise ValueError(
            f"Billing safety lock: model '{cleaned}' is blocked. "
            "Only 'openrouter/free' or models ending with ':free' are allowed."
        )
    return cleaned


def validate_quiz_json(raw_content: str) -> dict[str, Any]:
    """Extract and validate structured quiz JSON returned by OpenRouter or Ollama."""
    text = (raw_content or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("Model output did not contain a JSON object.")

    data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("Quiz JSON root must be an object.")

    raw_questions = data.get("questions")
    if not isinstance(raw_questions, list) or not raw_questions:
        raise ValueError("Quiz JSON must include a non-empty 'questions' list.")

    letter_map = {"A": 0, "B": 1, "C": 2, "D": 3}
    cleaned_questions: list[dict[str, Any]] = []

    for idx, item in enumerate(raw_questions, start=1):
        if not isinstance(item, dict):
            continue
        prompt = str(item.get("question") or item.get("prompt") or "").strip()
        options_raw = item.get("options") or item.get("choices") or []
        if not prompt or not isinstance(options_raw, list) or len(options_raw) < 4:
            raise ValueError(f"Question {idx} is missing a prompt or 4 options.")

        options = [re.sub(r"^[A-Da-d][\).:\-]\s*", "", str(opt).strip()) for opt in options_raw[:4]]
        ans = item.get("correct_index", item.get("answer", 0))

        if isinstance(ans, int) and 0 <= ans <= 3:
            correct_idx = ans
        elif isinstance(ans, str) and ans.strip().upper() in letter_map:
            correct_idx = letter_map[ans.strip().upper()]
        elif isinstance(ans, str) and ans.strip().isdigit() and 0 <= int(ans.strip()) <= 3:
            correct_idx = int(ans.strip())
        elif isinstance(ans, str) and ans.strip() in options:
            correct_idx = options.index(ans.strip())
        else:
            correct_idx = 0

        explanation = str(item.get("explanation") or "Review this concept in your lecture PDF.").strip()
        cleaned_questions.append(
            {
                "question": prompt,
                "options": options,
                "correct_index": correct_idx,
                "explanation": explanation,
            }
        )

    if not cleaned_questions:
        raise ValueError("No valid questions were produced.")

    title = str(data.get("title") or "LearnShift Practice Quiz").strip()
    return {"title": title, "questions": cleaned_questions}


def _call_openrouter_with_deadline(
    api_key: str,
    model_id: str,
    user_prompt: str,
    timeout_seconds: float,
) -> dict[str, Any]:
    """Call OpenRouter free model enforced by a strict wall-clock timeout."""
    assert_free_model(model_id)

    def _worker() -> dict[str, Any]:
        client = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=0,
        )
        response = client.chat.completions.create(
            model=model_id,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.3,
        )
        content = response.choices[0].message.content or ""
        quiz = validate_quiz_json(content)
        quiz["model_used"] = model_id
        quiz["provider"] = "openrouter"
        return quiz

    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_worker)
    try:
        return future.result(timeout=timeout_seconds)
    except FuturesTimeoutError as exc:
        raise TimeoutError(f"OpenRouter exceeded {timeout_seconds:.0f}s timeout") from exc
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def call_ollama_quiz(
    pdf_text: str,
    params: dict[str, Any],
    base_url: str | None = None,
    model_name: str | None = None,
    timeout_seconds: float | None = None,
) -> dict[str, Any]:
    """Generate quiz JSON locally via Ollama (default: llama3.2) as failsafe backup."""
    raw_base = (base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")
    if raw_base.endswith("/v1"):
        raw_base = raw_base[:-3]
    ollama_model = (model_name or os.getenv("OLLAMA_MODEL", "llama3.2")).strip()
    ollama_timeout = float(timeout_seconds or os.getenv("OLLAMA_TIMEOUT_SECONDS", "90"))

    focus_note = params.get("focus") or "Cover the core concepts across the lecture notes."
    user_prompt = (
        f"Generate exactly {params['total_questions']} multiple-choice questions in JSON.\n"
        f"Focus instructions: {focus_note}\n\n"
        f"--- LECTURE PDF TEXT ---\n{pdf_text[:8000]}"
    )

    payload = json.dumps(
        {
            "model": ollama_model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            "format": "json",
            "stream": False,
            "options": {"temperature": 0.2},
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        f"{raw_base}/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=ollama_timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Local Ollama failsafe unreachable at {raw_base} (ensure 'ollama serve' and "
            f"'ollama pull {ollama_model}' are ready): {exc}"
        ) from exc

    content = (body.get("message") or {}).get("content", "")
    quiz = validate_quiz_json(content)
    quiz["model_used"] = f"ollama/{ollama_model}"
    quiz["provider"] = "ollama"
    return quiz


def _build_offline_demo_quiz(pdf_text: str, params: dict[str, Any]) -> dict[str, Any]:
    """Last-resort demo fallback if neither OpenRouter nor local Ollama is active."""
    lines = [ln.strip() for ln in pdf_text.splitlines() if len(ln.strip()) > 25]
    heading = next((ln.strip() for ln in pdf_text.splitlines() if 4 <= len(ln.strip()) <= 60), "Lecture Study Notes")
    count = min(params["total_questions"], max(3, min(10, len(lines))))

    questions: list[dict[str, Any]] = []
    for i in range(count):
        fact = lines[i % len(lines)]
        distractor_1 = lines[(i + 2) % len(lines)][:110]
        distractor_2 = "It ignores input observations and returns a fixed constant."
        distractor_3 = "It applies exclusively to analog hardware without software."
        options = [fact[:120], distractor_1, distractor_2, distractor_3]
        shift = i % 4
        rotated = options[shift:] + options[:shift]
        questions.append(
            {
                "question": f"Based on {heading}, which statement is accurate? (Q{i + 1})",
                "options": rotated,
                "correct_index": rotated.index(fact[:120]),
                "explanation": f"Stated in the lecture notes: {fact}",
            }
        )

    return {
        "title": f"{heading} (Offline Demo)",
        "questions": questions,
        "model_used": "offline-demo",
        "provider": "offline",
    }


def generate_quiz(
    pdf_text: str,
    params: dict[str, Any],
    allow_offline_fallback: bool = False,
    on_status: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """
    Try free OpenRouter within OPENROUTER_TIMEOUT_SECONDS; on timeout or error,
    immediately switch to local Ollama (llama3.2) failsafe.
    """
    api_key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
    openrouter_timeout = float(os.getenv("OPENROUTER_TIMEOUT_SECONDS", "20"))
    ollama_model = (os.getenv("OLLAMA_MODEL", "llama3.2")).strip()

    focus_note = params.get("focus") or "Cover the most important concepts evenly across the document."
    user_prompt = (
        f"Generate exactly {params['total_questions']} multiple-choice questions.\n"
        f"Focus instructions: {focus_note}\n\n"
        f"--- LECTURE PDF TEXT ---\n{pdf_text[:18000]}"
    )

    openrouter_error: str | None = None
    if api_key and api_key != "your_openrouter_api_key_here":
        primary = assert_free_model(os.getenv("OPENROUTER_MODEL", "openrouter/free"))
        if on_status:
            on_status(f"Calling OpenRouter ({primary}, {openrouter_timeout:.0f}s max timeout)...")
        try:
            return _call_openrouter_with_deadline(api_key, primary, user_prompt, openrouter_timeout)
        except Exception as exc:
            openrouter_error = str(exc)
            if on_status:
                on_status(
                    f"OpenRouter failsafe triggered ({openrouter_error}) -> switching to local Ollama ({ollama_model})..."
                )
    else:
        openrouter_error = "OPENROUTER_API_KEY not set"
        if on_status:
            on_status(f"No OpenRouter key set -> using local Ollama ({ollama_model})...")

    try:
        return call_ollama_quiz(pdf_text, params, model_name=ollama_model)
    except Exception as ollama_exc:
        if allow_offline_fallback:
            if on_status:
                on_status(f"Local Ollama unavailable ({ollama_exc}) -> using offline demo sample.")
            return _build_offline_demo_quiz(pdf_text, params)
        raise RuntimeError(
            f"OpenRouter failed ({openrouter_error}) and local Ollama failsafe failed ({ollama_exc})."
        ) from ollama_exc
