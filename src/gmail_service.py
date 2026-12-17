"""
Gmail API polling, PDF attachment download, pypdf text extraction, and email replies.
"""

from __future__ import annotations

import base64
import html
import json
import os
import re
from email.message import EmailMessage
from email.utils import parseaddr
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DOWNLOADS_DIR = ROOT_DIR / "downloads"
PROCESSED_FILE = ROOT_DIR / "processed_ids.json"

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]


class _PlainTextHTMLParser(HTMLParser):
    """Simple stdlib HTML-to-text fallback for HTML-only email bodies."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"br", "p", "div", "li"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def text(self) -> str:
        lines = [line.strip() for line in "".join(self.parts).splitlines()]
        return "\n".join(line for line in lines if line)


def _is_client_secret(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return isinstance(data, dict) and ("installed" in data or "web" in data)
    except Exception:
        return False


def get_gmail_service() -> Any:
    """Authenticate via OAuth 2.0 and return an authorized Gmail API service."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    creds_path = ROOT_DIR / os.getenv("GMAIL_CREDENTIALS_FILE", "credentials.json")
    token_path = ROOT_DIR / os.getenv("GMAIL_TOKEN_FILE", "token.json")

    # Guard against accidental swap where token.json holds OAuth client secrets
    if not creds_path.exists() and _is_client_secret(token_path):
        creds_path = token_path
        token_path = ROOT_DIR / "authorized_token.json"

    creds = None
    if token_path.exists() and not _is_client_secret(token_path):
        try:
            creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
        except Exception:
            creds = None

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:
                creds = None

        if not creds or not creds.valid:
            if not creds_path.exists():
                raise FileNotFoundError(
                    f"Missing Gmail OAuth credentials at {creds_path}. "
                    "Place credentials.json in the project root folder."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), SCOPES)
            creds = flow.run_local_server(port=0)

        token_path.write_text(creds.to_json(), encoding="utf-8")

    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def load_processed_ids() -> set[str]:
    if not PROCESSED_FILE.exists():
        return set()
    try:
        return {str(x) for x in json.loads(PROCESSED_FILE.read_text(encoding="utf-8"))}
    except Exception:
        return set()


def mark_email_processed(email_id: str) -> None:
    ids = load_processed_ids()
    ids.add(str(email_id))
    PROCESSED_FILE.write_text(json.dumps(sorted(ids), indent=2), encoding="utf-8")


def _decode_b64(data: str | None) -> bytes:
    if not data:
        return b""
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded.encode("utf-8"))


def _extract_body_and_pdf(service: Any, msg_id: str, payload: dict[str, Any]) -> tuple[str, Path | None]:
    """Walk MIME parts to get email body text and download the first PDF attachment."""
    plain_chunks: list[str] = []
    html_chunks: list[str] = []
    pdf_path: Path | None = None

    def _walk(part: dict[str, Any]) -> None:
        nonlocal pdf_path
        mime = (part.get("mimeType") or "").lower()
        filename = (part.get("filename") or "").strip()
        body = part.get("body") or {}

        is_pdf = filename.lower().endswith(".pdf") or mime == "application/pdf"
        if is_pdf and pdf_path is None:
            raw_bytes = b""
            if body.get("data"):
                raw_bytes = _decode_b64(body["data"])
            elif body.get("attachmentId"):
                att = (
                    service.users()
                    .messages()
                    .attachments()
                    .get(userId="me", messageId=msg_id, id=body["attachmentId"])
                    .execute()
                )
                raw_bytes = _decode_b64(att.get("data"))

            if raw_bytes:
                DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
                safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", filename or "document.pdf")
                if not safe_name.lower().endswith(".pdf"):
                    safe_name += ".pdf"
                pdf_path = DOWNLOADS_DIR / f"{msg_id}_{safe_name}"
                pdf_path.write_bytes(raw_bytes)
            return

        if mime == "text/plain" and body.get("data") and not filename:
            plain_chunks.append(_decode_b64(body["data"]).decode("utf-8", errors="replace"))
        elif mime == "text/html" and body.get("data") and not filename:
            html_chunks.append(_decode_b64(body["data"]).decode("utf-8", errors="replace"))

        for sub in part.get("parts") or []:
            _walk(sub)

    _walk(payload)

    if plain_chunks:
        text_body = "\n".join(c.strip() for c in plain_chunks if c.strip())
    elif html_chunks:
        parser = _PlainTextHTMLParser()
        parser.feed("\n".join(html_chunks))
        text_body = parser.text()
    else:
        text_body = ""

    return text_body.strip(), pdf_path


def fetch_quiz_emails(service: Any, trigger_subject: str | None = None, max_results: int = 5) -> list[dict[str, Any]]:
    """Fetch unread inbox emails matching the trigger subject."""
    subject_filter = trigger_subject or os.getenv("TRIGGER_SUBJECT", "LearnShift Quiz")
    query = f'in:inbox is:unread subject:"{subject_filter}"'
    processed = load_processed_ids()

    resp = service.users().messages().list(userId="me", q=query, maxResults=20).execute()
    refs = resp.get("messages") or []

    emails: list[dict[str, Any]] = []
    for ref in refs:
        msg_id = str(ref.get("id", ""))
        if not msg_id or msg_id in processed:
            continue

        raw = service.users().messages().get(userId="me", id=msg_id, format="full").execute()
        payload = raw.get("payload") or {}
        headers = {
            str(h.get("name", "")).lower(): str(h.get("value", ""))
            for h in (payload.get("headers") or [])
        }

        from_raw = headers.get("from", "Student")
        display_name, sender_email = parseaddr(from_raw)
        student_label = display_name.strip() or (sender_email.split("@")[0] if sender_email else "Student")

        body_text, pdf_path = _extract_body_and_pdf(service, msg_id, payload)
        if not body_text:
            body_text = str(raw.get("snippet") or "").strip()

        emails.append(
            {
                "id": msg_id,
                "thread_id": str(raw.get("threadId", "")),
                "sender_raw": from_raw,
                "sender_email": sender_email or from_raw,
                "student_name": student_label,
                "subject": headers.get("subject", subject_filter),
                "message_id_header": headers.get("message-id", ""),
                "references": headers.get("references", ""),
                "body": body_text,
                "pdf_path": pdf_path,
            }
        )
        if len(emails) >= max_results:
            break

    return emails


def extract_pdf_text(pdf_path: Path | None) -> tuple[bool, str, str]:
    """Extract selectable text from a PDF file using pypdf (with PyPDF2 fallback)."""
    if pdf_path is None or not Path(pdf_path).exists():
        return False, "", "No PDF attachment was found in your email."

    try:
        try:
            from pypdf import PdfReader
        except ImportError:
            from PyPDF2 import PdfReader  # type: ignore[no-redef]

        reader = PdfReader(str(pdf_path))
        pages_text = [(page.extract_text() or "").strip() for page in reader.pages]
        combined = "\n\n".join(p for p in pages_text if p).strip()
    except Exception as exc:
        return False, "", f"Could not read the attached PDF file ({exc})."

    if len(combined) < 40:
        return False, "", "The attached PDF has no readable text (it may be blank or scanned as an image)."

    return True, combined, ""


def _send_message(service: Any, msg: EmailMessage, thread_id: str = "") -> str:
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
    body: dict[str, Any] = {"raw": raw}
    if thread_id:
        body["threadId"] = thread_id
    sent = service.users().messages().send(userId="me", body=body).execute()
    return str(sent.get("id", ""))


def _prepare_reply_headers(
    email_item: dict[str, Any],
    plain_text: str,
    html_body: str | None = None,
) -> EmailMessage:
    msg = EmailMessage()
    msg["To"] = email_item["sender_email"]
    orig_sub = email_item.get("subject", "LearnShift Quiz")
    msg["Subject"] = orig_sub if orig_sub.lower().startswith("re:") else f"Re: {orig_sub}"

    if email_item.get("message_id_header"):
        msg["In-Reply-To"] = email_item["message_id_header"]
        refs = email_item.get("references", "").strip()
        msg["References"] = f"{refs} {email_item['message_id_header']}".strip()

    msg.set_content(plain_text)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    return msg


def _wrap_email_card(badge_text: str, inner_rows_html: str) -> str:
    """Wrap email content in a monochromatic editorial black-and-white HTML card."""
    safe_badge = html.escape(badge_text)
    return f"""<!DOCTYPE html>
<html lang="en">
<body style="margin:0;padding:0;background-color:#f2f2f2;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#111111;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#f2f2f2;padding:28px 14px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background-color:#ffffff;border:1px solid #d4d4d4;border-top:5px solid #111111;border-radius:10px;overflow:hidden;">
          <!-- Masthead -->
          <tr>
            <td style="padding:20px 26px 16px;border-bottom:1px solid #e6e6e6;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                <tr>
                  <td align="left" valign="middle">
                    <span style="display:inline-block;background-color:#111111;color:#ffffff;font-weight:800;font-size:12px;letter-spacing:0.04em;padding:5px 8px;border-radius:5px;vertical-align:middle;">LS</span>
                    <span style="display:inline-block;margin-left:8px;font-size:13px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;color:#111111;vertical-align:middle;">LearnShift</span>
                  </td>
                  <td align="right" valign="middle">
                    <span style="display:inline-block;background-color:#111111;color:#ffffff;font-family:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace;font-size:11px;font-weight:700;letter-spacing:0.06em;padding:4px 9px;border-radius:999px;text-transform:uppercase;">{safe_badge}</span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          {inner_rows_html}

          <!-- Editorial Footer -->
          <tr>
            <td style="padding:16px 26px 20px;background-color:#fafafa;border-top:1px solid #e6e6e6;">
              <p style="margin:0 0 4px;font-size:12px;font-weight:600;color:#222222;">Built for focused study — just your notes and the clock.</p>
              <p style="margin:0;font-size:11px;color:#737373;">LearnShift Study Agent &bull; Reply with a new lecture PDF anytime.</p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


def send_quiz_reply(
    service: Any,
    email_item: dict[str, Any],
    html_path: Path,
    quiz_title: str,
    params: dict[str, Any],
) -> str:
    """Email the generated interactive HTML quiz file back to the sender with a styled HTML email."""
    student_raw = email_item.get("student_name", "there")
    q_count = int(params["total_questions"])
    t_sec = int(params["time_per_question"])
    focus_raw = params.get("focus") or "Full lecture overview"
    total_sec = q_count * t_sec
    est_label = f"~{max(1, round(total_sec / 60))}m" if total_sec >= 60 else f"{total_sec}s"

    plain_body = (
        f"Hi {student_raw},\n\n"
        f"Your interactive timed quiz '{quiz_title}' is ready!\n\n"
        f"- Questions: {q_count}\n"
        f"- Timer: {t_sec} seconds per question\n"
        f"- Focus: {focus_raw}\n\n"
        "How to take your quiz:\n"
        f"1. Download the attached file ({html_path.name}).\n"
        "2. Open it in any web browser (Chrome, Safari, Edge, or Firefox).\n"
        "3. Beat the timer and review explanations at the end.\n\n"
        "— LearnShift Study Agent"
    )

    student = html.escape(str(student_raw))
    title = html.escape(str(quiz_title))
    focus = html.escape(str(focus_raw))
    fname = html.escape(html_path.name)

    inner_html = f"""
          <!-- Greeting & Title -->
          <tr>
            <td style="padding:24px 26px 10px;">
              <p style="margin:0 0 6px;font-size:13px;color:#666666;">Hi {student}, your study session is compiled.</p>
              <h1 style="margin:0;font-size:22px;line-height:1.3;font-weight:800;letter-spacing:-0.02em;color:#111111;">{title}</h1>
            </td>
          </tr>

          <!-- 3-Column Spec Tiles -->
          <tr>
            <td style="padding:12px 26px 14px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:separate;border-spacing:0;">
                <tr>
                  <td width="32%" style="background-color:#f5f5f5;border:1px solid #dcdcdc;border-radius:8px;padding:12px 10px;text-align:center;">
                    <div style="font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:20px;font-weight:800;color:#111111;">{q_count:02d}</div>
                    <div style="font-size:10px;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;color:#666666;margin-top:3px;">Questions</div>
                  </td>
                  <td width="2%"></td>
                  <td width="32%" style="background-color:#f5f5f5;border:1px solid #dcdcdc;border-radius:8px;padding:12px 10px;text-align:center;">
                    <div style="font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:20px;font-weight:800;color:#111111;">{t_sec}s</div>
                    <div style="font-size:10px;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;color:#666666;margin-top:3px;">Per Question</div>
                  </td>
                  <td width="2%"></td>
                  <td width="32%" style="background-color:#f5f5f5;border:1px solid #dcdcdc;border-radius:8px;padding:12px 10px;text-align:center;">
                    <div style="font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:20px;font-weight:800;color:#111111;">{est_label}</div>
                    <div style="font-size:10px;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;color:#666666;margin-top:3px;">Max Clock</div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Focus Callout -->
          <tr>
            <td style="padding:2px 26px 16px;">
              <div style="background-color:#f7f7f7;border-left:3px solid #111111;padding:10px 14px;border-radius:0 6px 6px 0;">
                <div style="font-size:10px;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;color:#666666;margin-bottom:2px;">Study Focus</div>
                <div style="font-size:13px;color:#111111;line-height:1.45;">{focus}</div>
              </div>
            </td>
          </tr>

          <!-- Attached File Ticket -->
          <tr>
            <td style="padding:0 26px 18px;">
              <div style="border:1.5px dashed #111111;border-radius:8px;padding:12px 14px;background-color:#ffffff;">
                <span style="display:inline-block;background-color:#111111;color:#ffffff;font-size:10px;font-weight:700;letter-spacing:0.06em;padding:3px 7px;border-radius:4px;text-transform:uppercase;margin-bottom:6px;">Attached Quiz File</span>
                <div style="font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px;font-weight:700;color:#111111;word-break:break-all;">{fname}</div>
                <div style="font-size:11.5px;color:#666666;margin-top:2px;">Self-contained interactive webpage &bull; Runs offline in any browser</div>
              </div>
            </td>
          </tr>

          <!-- 01 / 02 / 03 Launch Steps -->
          <tr>
            <td style="padding:0 26px 24px;">
              <div style="font-size:11px;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;color:#666666;margin-bottom:10px;">How to Launch</div>
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:13px;color:#1f1f1f;">
                <tr>
                  <td width="30" valign="top" style="padding-bottom:8px;"><span style="display:inline-block;width:20px;height:20px;line-height:20px;text-align:center;background-color:#111111;color:#ffffff;font-size:10px;font-weight:700;border-radius:4px;">01</span></td>
                  <td valign="top" style="padding-bottom:8px;">Download the attached <strong>.html</strong> file from this email.</td>
                </tr>
                <tr>
                  <td width="30" valign="top" style="padding-bottom:8px;"><span style="display:inline-block;width:20px;height:20px;line-height:20px;text-align:center;background-color:#111111;color:#ffffff;font-size:10px;font-weight:700;border-radius:4px;">02</span></td>
                  <td valign="top" style="padding-bottom:8px;">Open it in Chrome, Safari, Edge, or Firefox (no internet needed).</td>
                </tr>
                <tr>
                  <td width="30" valign="top"><span style="display:inline-block;width:20px;height:20px;line-height:20px;text-align:center;background-color:#111111;color:#ffffff;font-size:10px;font-weight:700;border-radius:4px;">03</span></td>
                  <td valign="top">Answer before each timer hits zero and review full explanations at the end.</td>
                </tr>
              </table>
            </td>
          </tr>
    """

    msg = _prepare_reply_headers(email_item, plain_body, _wrap_email_card("Quiz Ready", inner_html))
    msg.add_attachment(
        html_path.read_bytes(),
        maintype="text",
        subtype="html",
        filename=html_path.name,
    )
    return _send_message(service, msg, email_item.get("thread_id", ""))


def send_error_reply(service: Any, email_item: dict[str, Any], reason: str) -> str:
    """Send a monochromatic HTML instruction reply when a valid PDF attachment is missing or unreadable."""
    student_raw = email_item.get("student_name", "there")
    plain_body = (
        f"Hi {student_raw},\n\n"
        f"LearnShift received your email, but could not generate a quiz:\n"
        f"Reason: {reason}\n\n"
        "Please send a new email with:\n"
        "1. A text-readable PDF file attached.\n"
        "2. Optional settings in the email body, for example:\n"
        "   Questions: 10\n"
        "   Time: 30\n"
        "   Topic: Key concepts from chapter 1\n\n"
        "— LearnShift Study Agent"
    )

    student = html.escape(str(student_raw))
    safe_reason = html.escape(str(reason))

    inner_html = f"""
          <tr>
            <td style="padding:24px 26px 12px;">
              <p style="margin:0 0 6px;font-size:13px;color:#666666;">Hi {student}, we caught your request — one piece was missing.</p>
              <h1 style="margin:0;font-size:20px;line-height:1.3;font-weight:800;color:#111111;">Readable PDF Attachment Needed</h1>
            </td>
          </tr>
          <tr>
            <td style="padding:4px 26px 16px;">
              <div style="background-color:#f5f5f5;border-left:3px solid #111111;padding:11px 14px;border-radius:0 6px 6px 0;font-size:13px;color:#111111;">
                <strong>What happened:</strong> {safe_reason}
              </div>
            </td>
          </tr>
          <tr>
            <td style="padding:0 26px 24px;">
              <p style="margin:0 0 8px;font-size:13px;color:#222222;">Send a fresh email with a selectable-text <strong>.pdf</strong> attached and optional body parameters:</p>
              <pre style="margin:0;background-color:#111111;color:#ffffff;padding:14px 16px;border-radius:8px;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;line-height:1.55;">Questions: 10
Time: 30
Topic: Core concepts and definitions</pre>
            </td>
          </tr>
    """

    msg = _prepare_reply_headers(email_item, plain_body, _wrap_email_card("PDF Needed", inner_html))
    return _send_message(service, msg, email_item.get("thread_id", ""))
