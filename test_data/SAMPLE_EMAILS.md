# Sample Incoming Emails for LearnShift

Use any of the ready-to-send email examples below to test **LearnShift** end-to-end with your personal Gmail inbox.

> **Important:** The email **Subject** must include `LearnShift Quiz` (the default `TRIGGER_SUBJECT` in `.env`), and the email must remain **unread** in your inbox so the polling agent picks it up.

---

## Example 1 — Custom Question Count, Timer, and Focus Topic

- **To:** `<your-personal-gmail-address>`
- **Subject:** `LearnShift Quiz`
- **Attachment:** `test_data/01_Search_Algorithms_Notes.pdf`
- **Email Body:**

```text
Questions: 6
Time: 25
Topic: Focus on BFS vs DFS, A* search evaluation function, and heuristic admissibility
```

**Expected Agent Behavior:**
1. Detects unread email matching `LearnShift Quiz`.
2. Downloads `01_Search_Algorithms_Notes.pdf` into `downloads/` and extracts its text via `pypdf`.
3. Parses `total_questions = 6`, `time_per_question = 25`, and the focus instruction.
4. Calls OpenRouter's free model (`openrouter/free`) to generate 6 multiple-choice questions with explanations.
5. Replies to the thread with an attached `.html` interactive timed quiz and logs a row to `students.csv`.

---

## Example 2 — Default Settings (No Parameters in Body)

- **To:** `<your-personal-gmail-address>`
- **Subject:** `LearnShift Quiz - Machine Learning Review`
- **Attachment:** `test_data/02_Machine_Learning_Basics.pdf`
- **Email Body:**

```text
Hi LearnShift, please make me a practice quiz from today's lecture slides!
```

**Expected Agent Behavior:**
1. Automatically applies safe default parameters: **10 questions** and **30 seconds per question**.
2. Generates a 10-question interactive HTML quiz covering Supervised Learning, Gradient Descent, Overfitting, and Precision/Recall/F1.
3. Emails the `.html` quiz back and records the run in `students.csv`.

---

## Example 3 — Natural-Language Settings

- **To:** `<your-personal-gmail-address>`
- **Subject:** `LearnShift Quiz`
- **Attachment:** `test_data/03_Neural_Networks_Intro.pdf`
- **Email Body:**

```text
Please generate 8 questions with 40 seconds per question focusing on ReLU, Softmax, and Backpropagation.
```

**Expected Agent Behavior:**
1. Parses `8` questions and `40` seconds per question from plain English.
2. Focuses questions on activation functions and backpropagation.
3. Replies with the self-contained `.html` quiz attachment.

---

## Example 4 — Missing PDF Validation Test (Error Handling)

- **To:** `<your-personal-gmail-address>`
- **Subject:** `LearnShift Quiz`
- **Attachment:** *(None)*
- **Email Body:**

```text
Questions: 5
Time: 20
```

**Expected Agent Behavior:**
1. Detects missing PDF attachment, **skips LLM generation** (zero API tokens used), and emails a helpful instruction reply explaining how to attach a readable PDF.
2. Logs status `error_no_pdf` in `students.csv` and returns cleanly to `Waiting for email`.
