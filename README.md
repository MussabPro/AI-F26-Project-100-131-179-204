# LearnShift — Email-Driven Interactive Quiz Agent

**LearnShift** is a Python study agent that monitors a Gmail inbox for unread quiz requests (matching the subject `LearnShift Quiz`), extracts text locally from attached lecture PDFs using `pypdf`, generates structured multiple-choice questions through **free OpenRouter models** via the OpenAI Python SDK, compiles a self-contained **interactive timed HTML quiz**, emails it back to the sender, logs non-sensitive activity to `students.csv`, and displays real-time pipeline status on a local Flask web dashboard.

## Team (`AI-F26-Project-100-131-179-204`)

| Name            | Roll No.     | GitHub                                   | Module Ownership                                                    |
| --------------- | ------------ | ---------------------------------------- | ------------------------------------------------------------------- |
| Ali Hussnain    | 24014119-100 | https://github.com/alihussnaintarar8-max | Gmail API polling, PDF extraction (`pypdf`), email replies, test PDFs |
| Mussab          | 24014119-131 | https://github.com/MussabPro             | Email parameter parser, system prompt, free OpenRouter LLM flow      |
| Teham Farooq    | 24014119-179 | https://github.com/TehamFarooq           | Interactive timed HTML quiz builder, `.gitignore`, `students.csv`   |
| Muhammad Haseeb | 24014119-204 | https://github.com/haseeb-ai-bot         | Live Flask workflow dashboard, `main.py` integration, documentation |

---

## Project Structure

```text
AI-F26-Project-100-131-179-204/
├── main.py                        # Starts Flask dashboard + Gmail polling loop (plus --demo)
├── requirements.txt               # Python package dependencies
├── .env.example                   # Safe template for local environment variables
├── .gitignore                     # Excludes .env, OAuth tokens, .venv/, downloads/, and quizzes/
├── students.csv                   # Tracked non-sensitive log of generated student quizzes
├── reset.sh                       # Resets downloads/, quizzes/, processed_ids.json, and students.csv
├── PROPOSAL.md                    # Approved project proposal and architecture diagram
├── src/
│   ├── __init__.py                # Source package initializer
│   ├── gmail_service.py           # Gmail OAuth 2.0, unread polling, PDF download/pypdf, replies
│   ├── param_parser.py            # Email body parameter parser with safe default settings
│   ├── quiz_generator.py          # Free-only OpenRouter JSON quiz generator + schema validator
│   ├── quiz_builder.py            # Self-contained HTML quiz compiler + students.csv logger
│   ├── dashboard.py               # Local Flask server (127.0.0.1:5050) + instant status tracker
│   └── templates/
│       ├── quiz_template.html     # Offline-ready interactive timed HTML quiz UI
│       └── dashboard.html         # Live workflow visualization & local demo trigger UI
└── test_data/
    ├── 01_Search_Algorithms_Notes.pdf
    ├── 02_Machine_Learning_Basics.pdf
    ├── 03_Neural_Networks_Intro.pdf
    └── SAMPLE_EMAILS.md           # Copy-paste email examples & trigger subject guide
```

---

## Setup & Running `main.py` (with Virtual Environment)

### 1. Create and Activate a Virtual Environment

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Windows (Command Prompt):**
```bat
python -m venv .venv
.venv\Scripts\activate.bat
pip install -r requirements.txt
```

### 2. Configure `.env` (Free OpenRouter API Key)

```bash
cp .env.example .env       # On Windows CMD: copy .env.example .env
```

Open `.env` and paste your OpenRouter API key (and optional local Ollama failsafe settings):

```env
OPENROUTER_API_KEY=sk-or-v1-...
OPENROUTER_MODEL=openrouter/free
OPENROUTER_TIMEOUT_SECONDS=20

OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.2
TRIGGER_SUBJECT=LearnShift Quiz
```

> **Billing Safety Lock & Local Failsafe:** `src/quiz_generator.py` strictly enforces free OpenRouter models (`openrouter/free` or slugs ending in `:free`). If OpenRouter takes longer than `OPENROUTER_TIMEOUT_SECONDS` (default `20s`) or hits a rate limit, LearnShift automatically fails over to local **Ollama (`llama3.2`)**.

### 3. Add Gmail OAuth Credentials (for Live Email Polling)

1. In Google Cloud Console, enable the **Gmail API** and create an **OAuth 2.0 Client ID** (*Desktop App*).
2. Download the JSON file and save it as `credentials.json` in the project root folder (ignored by `.gitignore`).
3. On first run, a browser window opens once for OAuth consent and saves `token.json` locally.

---

## Run the Application (`main.py`)

Make sure your virtual environment (`.venv`) is active, then run:

### Option A — Full Live Mode (Gmail Polling + Web Dashboard)

```bash
python main.py
```

- Open **http://127.0.0.1:5050** in your browser to watch live stages, instant logs, and `students.csv` updates.
- Send an email to your Gmail address with subject **`LearnShift Quiz`**, attach one of the PDFs in `test_data/`, and optionally specify settings in the body (see `test_data/SAMPLE_EMAILS.md`).

### Option B — Instant 5-Minute Class Demo (`--demo`)

```bash
python main.py --demo
```

- Runs a real lecture PDF from `test_data/` through PDF extraction, parameter parsing, quiz generation, HTML quiz compilation (`quizzes/`), and `students.csv` logging, and serves the live dashboard at **http://127.0.0.1:5050** (where you can also click **Run Local Demo** or **Open Quiz** directly).
- To run a single demo pass in the terminal and exit without starting the web server:

```bash
python main.py --demo --once
```

### Reset Local Data to Base State

To clear all downloaded PDFs (`downloads/`), generated HTML quizzes (`quizzes/`), processed Gmail message IDs (`processed_ids.json`), and reset `students.csv` back to its clean header:

```bash
./reset.sh
```
