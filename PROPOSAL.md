# LearnShift

## Team

| Name            | Roll Number  | GitHub                                   |
| --------------- | ------------ | ---------------------------------------- |
| Ali Hussnain    | 24014119-100 | https://github.com/alihussnaintarar8-max |
| Mussab          | 24014119-131 | https://github.com/MussabPro             |
| Teham Farooq    | 24014119-179 | https://github.com/TehamFarooq           |
| Muhammad Haseeb | 24014119-204 | https://github.com/haseeb-ai-bot         |

## Idea

**One sentence:** LearnShift is an email-driven study agent that reads an incoming email and its attached PDF via the Gmail API, generates a customized interactive timed HTML quiz using free OpenRouter models through the OpenAI SDK, emails the quiz back to the sender, and displays the live workflow on a local web dashboard.

**Who uses it and why:** University students and instructors regularly study from long lecture slides and PDF notes, but turning those readings into timed practice quizzes by hand is slow and repetitive. LearnShift lets anyone simply email a PDF with optional instructions (such as number of questions or time per question) and receive a ready-to-open interactive timed HTML quiz in their inbox within moments, while a local web server shows every stage of the pipeline in real time.

## Agent Design

**What it perceives (input):** LearnShift monitors an inbox through the Gmail API for unread emails matching a trigger subject (for example, `LearnShift Quiz`). From each matching email, it reads the sender metadata, the email body (which may contain topic instructions and optional parameters such as total questions and seconds per question), and the attached PDF document, whose text is extracted locally using `pypdf`.

**How it decides:**

1. **Validation and parameter rules:** The agent first checks whether a valid, text-readable PDF is attached. If the attachment is missing or empty, it skips model generation and prepares a helpful error reply. Next, it parses the email body for quiz settings (`total_questions`, `time_per_question`, and focus instructions); whenever any parameter is missing or out of range, it applies safe defaults (10 questions and 30 seconds per question).
2. **Model-driven quiz generation:** Using a structured system prompt and the OpenAI Python SDK configured for free OpenRouter models, the agent analyzes the extracted PDF text alongside the email body instructions to select key testable concepts and output structured JSON questions (prompt, four options, correct answer, and explanation). It validates the JSON schema and retries or falls back to a secondary free model if the output is malformed.

**What it does (output / action):**

1. **Interactive HTML quiz & email reply:** Compiles the validated quiz data into a self-contained HTML webpage featuring an interactive timed quiz (per-question countdown timer, progress tracker, automatic scoring, and answer review) and emails that `.html` file back to the sender via the Gmail API.
2. **Live local web interface:** Runs a local Flask web dashboard on `localhost` that shows real-time agent status as emails arrive, PDFs are parsed, quizzes are generated, and replies are sent.
3. **Local storage & CSV record keeping:** Saves downloaded PDFs and generated HTML quizzes locally inside `.gitignore`-excluded folders so private credentials, tokens, attachments, and generated quiz files are never committed, while logging non-sensitive student quiz records (student identifier/name, quiz topic, question count, timer setting, timestamp, and status) into a tracked `students.csv` file in the repository.

## Plan

| Milestone | Goal | Owner |
|---|---|---|
| 1 | Gmail API polling, PDF attachment download, text extraction with `pypdf`, and email replies | Ali Hussnain |
| 2 | Email parameter parser with defaults, system prompt design, and OpenRouter (OpenAI SDK) flow | Mussab |
| 3 | Interactive timed HTML quiz builder, `.gitignore` storage rules, and `students.csv` logging | Teham Farooq |
| 4 | Local Flask web server showing live workflow states and recent quiz activity | Muhammad Haseeb |
| 5 | End-to-end integration, README, fresh-clone testing, and five-minute demo practice | Everyone |

## Risks

| What could go wrong | What we will do about it |
|---|---|
| Free OpenRouter model hits a rate limit or returns malformed JSON | Validate the JSON schema automatically, retry once, and keep a secondary free OpenRouter model configured as a fallback |
| Sender omits quiz parameters or attaches a missing/unreadable PDF | Fall back to default quiz settings (10 questions, 30s per question) and reply with clear instructions when a PDF cannot be read |
| Slow internet or Gmail OAuth hiccup during the five-minute class demo | Refresh OAuth tokens before the demo and include a `--demo` local sample trigger so the full pipeline and dashboard can be shown |
| Generated files, tokens, or private emails accidentally enter Git | Ignore `.env`, `credentials.json`, `token.json`, `downloads/`, and `quizzes/` in `.gitignore`, committing only non-private records |