# Academic Integrity AI

A web-based platform that lets teachers upload student assignments,
research papers, project reports, essays, and source code, automatically
analyzes each one for AI-assistance indicators and potential plagiarism,
and gives teachers a structured (but always optional) workflow to review
and document their decision on flagged work.

> AI detection and similarity scores are **indicators, not proof of
> misconduct**. The tool never declares a student guilty -- every review
> case starts `OPEN` with a `PENDING` decision, and only a human teacher
> can change that.

---

## Table of contents

1. [How it works](#how-it-works)
2. [Features](#features)
3. [Technology stack](#technology-stack)
4. [Project structure](#project-structure)
5. [Installation](#installation)
6. [Environment variables](#environment-variables)
7. [Running locally](#running-locally)
8. [Demo accounts](#demo-accounts)
9. [Running tests](#running-tests)
10. [Deploying on Render](#deploying-on-render)
11. [Using PostgreSQL in production](#using-postgresql-in-production)
12. [External source checking (optional)](#external-source-checking-optional)
13. [Security notes](#security-notes)
14. [Limitations -- read before relying on this for real decisions](#limitations)
15. [Future improvements](#future-improvements)

---

## How it works

```
1. Teacher uploads a student's work
   (assignment, essay, research paper, project report, or source code)
                    |
                    v
2. The tool extracts text and analyzes it automatically -- no
   separate "run analysis" step
                    |
        +-----------+-----------+
        |           |           |
        v           v           v
   AI-assistance  Internal    External
     indicator   similarity    source
   (explainable   (vs. every    check
    heuristic,     other work    (optional,
    LOW/MEDIUM/    already in     SerpAPI)
    HIGH/          the system)
    CRITICAL)
        |           |           |
        +-----------+-----------+
                    |
                    v
3. Teacher gets a complete evidence pack: overall risk level,
   all three signals, and the matches/excerpts behind them
                    |
                    v (only if risk is MEDIUM or above, and only
                       if the teacher chooses to)
4. Teacher can open a REVIEW CASE to formally track their
   investigation: status, priority, notes, and a final decision --
   all set by the teacher, never by the tool
```

### Example evidence pack

```
AI Assistance Indicator: MEDIUM (42%)
  - Found 3 formulaic transition phrases ("in conclusion", "moreover")
  - Low vocabulary diversity across the document (ratio 0.31)
  - Automated indicator only: AI use cannot be proven from style alone.

Internal Similarity: 61% (MEDIUM) -- compared against 4 other uploads
  - Closest match: "Rahul Verma -- ML Overview Essay"

External Source Check: not configured

Overall Risk: MEDIUM
  -> A review case can be opened for this upload.
```

## Features

- Upload assignments, essays, research papers, project reports, or
  source code (PDF, DOCX, TXT, PY, JAVA, CPP, C, JS, HTML, CSS, MD)
- Automatic text extraction with friendly errors instead of crashes
- **AI-assistance indicator**: an explainable heuristic (LOW / MEDIUM /
  HIGH / CRITICAL) combining several independent signals -- formulaic
  phrasing, sentence-length uniformity, repeated openings, vocabulary
  diversity, abrupt style shifts, template-style headings for prose;
  comment density, line-length uniformity, naming style, and boilerplate
  comment phrasing for code. Never claims to prove AI use.
- **Internal similarity**: compares the new upload against *every* other
  work already in the system (not just this teacher's own uploads),
  blending TF-IDF cosine similarity with a sequence match
- **External source check**: optional (SerpAPI), and honest when it
  isn't configured rather than pretending to have searched the web
- **Overall risk** (LOW/MEDIUM/HIGH/CRITICAL): the worst of the three
  signals above, computed automatically, never hand-set
- **Review case workflow**: for MEDIUM-risk-or-above work, a teacher can
  open a case to track status (`OPEN` / `IN_REVIEW` / `CLEARED` /
  `CONFIRMED_CONCERN`), priority (`NORMAL` / `HIGH` / `CRITICAL`), notes,
  and a final decision (`PENDING` / `NO_ACTION` / `WARNING` /
  `ACADEMIC_REVIEW_REQUIRED` / `CONFIRMED_CONCERN`) -- filterable by
  status and priority
- **Grading**: every uploaded work (not just flagged ones) can be given
  marks (e.g. out of 100) and/or a Pass/Fail outcome, plus optional
  grading notes -- entirely manual and independent of the automated
  integrity analysis; the tool never computes or suggests a grade
- **Dashboard**: total uploads, analyzed count, open/in-review case
  counts, high/critical-risk counts, average AI score, average
  similarity, graded/passed/failed counts, average marks, a
  risk-distribution chart, and recent activity -- works correctly with
  zero data
- **Search, filter, and sort** uploads by student name/ID, title, work
  type, risk level, review status, grade, and marks
- **CSV export** of every upload with its scores, risk level, review
  case status, marks, and pass/fail outcome
- **Role-based access control**: teacher accounts get the full platform;
  student-role accounts can log in (to demonstrate RBAC) but get a
  clean 403 on every teacher/review route
- Delete an upload (and its analysis, review case, and file) at any time

## Technology stack

| Layer      | Choice |
|------------|--------|
| Backend    | Flask 3, Flask-Login, Flask-WTF (CSRF) |
| Database   | SQLAlchemy / Flask-SQLAlchemy -- SQLite locally, Postgres-ready in prod |
| Text extraction | `pypdf` (PDF), `python-docx` (DOCX), plain read for text/code files |
| Similarity | scikit-learn (TF-IDF + cosine similarity) blended with `difflib.SequenceMatcher` |
| AI indicator | Hand-written, explainable heuristic (no black-box model) |
| External search | Optional SerpAPI integration (`requests`) |
| Frontend   | Server-rendered Jinja2 templates, hand-written light-themed CSS with CSS-only charts and subtle animation (no JS framework) |
| Auth       | Werkzeug password hashing, session-based login, role-based access control |
| Deployment | Gunicorn, Render-compatible `Procfile` |
| Testing    | pytest (31 tests) |

## Project structure

```
academic-integrity-ai/
├── app.py                    # Flask app, all routes, run_analysis() pipeline, RBAC
├── config.py                 # Dev/Production/Testing config classes
├── models.py                 # User, StudentWork, WorkAnalysis, ReviewCase, SourceMatch
├── requirements.txt          # Runtime dependencies
├── requirements-dev.txt      # + pytest, for local development
├── pytest.ini
├── Procfile                  # gunicorn app:app  (for Render)
├── runtime.txt               # Python version pin for Render
├── .env.example                # Template for local environment variables
├── .gitignore
│
├── seed_demo.py                 # [DEV-ONLY] demo teacher + student, 2 similar essays, 1 review case
├── create_teacher.py            # [DEV-ONLY / controlled] create or update a teacher account
├── reset_teacher.py             # [DEV-ONLY] reset a teacher account's password
├── reset_users.py               # [DEV-ONLY, DESTRUCTIVE] wipe everything, recreate one demo teacher
├── check_database.py            # [DEV-ONLY] read-only DB summary
│
├── utils/
│   ├── document_extractor.py     # file-type detection + text extraction (PDF/DOCX/text/code)
│   ├── document_similarity.py    # TF-IDF + sequence-match similarity, risk levels
│   ├── document_ai_analyzer.py   # explainable AI-assistance heuristic (prose + code paths)
│   └── external_source_checker.py  # optional SerpAPI-based external search
│
├── templates/                   # Jinja2 HTML templates (incl. errors.html, restricted.html)
├── static/
│   ├── css/style.css              # light theme, CSS-only bar chart, gauges, animations
│   └── js/script.js
├── tests/
│   └── test_app.py               # pytest suite (31 tests)
├── instance/                      # SQLite DB lives here locally (git-ignored)
└── uploads/                       # Uploaded files stored here (git-ignored)
```

## Installation

```bash
git clone <your-repo-url>
cd academic-integrity-ai

python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate       # macOS / Linux

pip install -r requirements.txt
```

For running the test suite too:

```bash
pip install -r requirements-dev.txt
```

## Environment variables

Copy `.env.example` to `.env` and fill in what you need:

```bash
cp .env.example .env
```

| Variable      | Required?              | Purpose |
|---------------|-------------------------|---------|
| `FLASK_ENV`   | No (defaults to `development`) | `development`, `production`, or `testing` |
| `SECRET_KEY`  | **Yes, in production**  | Flask session/CSRF signing key. The app **refuses to start** in production without it. |
| `DATABASE_URL`| No (defaults to local SQLite) | Full DB connection string, e.g. a Postgres URL |
| `SERPAPI_API_KEY` | No | Enables external source checking. Without it, the app is honest that external checking isn't configured. |
| `DEMO_TEACHER_EMAIL` / `DEMO_TEACHER_PASSWORD` | No | Override the seed/demo teacher credentials |
| `DEMO_STUDENT_EMAIL` / `DEMO_STUDENT_PASSWORD` | No | Override the seed/demo student credentials |
| `PORT`        | No (defaults to 5000)   | Port for `python app.py`; Render sets this automatically |

Generate a real `SECRET_KEY` with:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

## Running locally

```bash
python -m venv venv
venv\Scripts\activate        # Windows (use `source venv/bin/activate` on macOS/Linux)
pip install -r requirements.txt
python seed_demo.py
python app.py
```

Open **http://127.0.0.1:5000**

## Demo accounts

`seed_demo.py` creates two **development-only** accounts and is safe to
run more than once (it updates existing demo records instead of
duplicating them):

| Role    | Email                | Password       |
|---------|-----------------------|----------------|
| Teacher | teacher@example.com   | ChangeMe@123   |
| Student | student@example.com   | Student@123    |

The teacher account gets two sample essays (deliberately similar to each
other, from two different "students") plus a sample review case already
opened on the flagged one -- so logging in shows the full workflow
immediately. The student account exists only to demonstrate role-based
access control: it can log in, but every teacher/review route returns a
403 for it.

## Running tests

```bash
pip install -r requirements-dev.txt
pytest
```

The suite (`tests/test_app.py`, 31 tests) covers: app startup,
registration, duplicate-email rejection, login success/failure,
unauthorized-route protection, role-based access control (student
accounts blocked with 403 from every teacher route), automatic analysis
on upload, unsupported/too-short/corrupt-file handling without crashing,
internal similarity correctly flagging reworded near-duplicates *and*
correctly leaving unrelated work unflagged, meaningful AI-indicator score
variation (not always LOW), a zero-data dashboard, cross-teacher access
denial, invalid work/case IDs, re-analysis recomputing (not duplicating)
the report, delete cascading to analysis/case/file, opening a review case
only for MEDIUM-risk-or-above work with a `PENDING` decision (never
pre-judged), updating a case's status/priority/notes/decision, case list
filtering, case ownership enforcement, CSV export (with and without
data), and 404/error-page handling. Tests run against an isolated
in-memory SQLite database and a temp upload folder -- they never touch
your local dev database or files.

## Deploying on Render

1. Push this repo to GitHub.
2. On [render.com](https://render.com): **New → Web Service**, connect
   the repo.
3. Settings:
   - **Build command:** `pip install -r requirements.txt`
   - **Start command:** `gunicorn app:app` (already in `Procfile`)
   - **Environment variables:**
     - `FLASK_ENV=production`
     - `SECRET_KEY` -- generate one (see above), paste it in
     - `DATABASE_URL` -- set this if using Postgres (see below)
     - `SERPAPI_API_KEY` -- optional, for external source checking
4. Deploy. Render gives you a public URL.
5. Create an account via `/register` in the browser, or run
   `python seed_demo.py` once from a Render shell (blocked automatically
   if `FLASK_ENV=production`, by design).

> **Free-tier disk note:** Render's free web service disks are
> ephemeral -- local SQLite data *and uploaded files* reset on
> redeploy/restart. For persistent data, use Render PostgreSQL for the
> database, and consider object storage for uploaded files in a real
> deployment.

## Using PostgreSQL in production

The app reads `DATABASE_URL` from the environment (see `config.py`),
including automatically normalizing the legacy `postgres://` scheme
some providers use to the `postgresql://` scheme SQLAlchemy 1.4+/2.x
requires.

1. Create a Render PostgreSQL instance (or any managed Postgres).
2. Copy its connection string into `DATABASE_URL`.
3. Redeploy. `db.create_all()` runs at startup and creates any missing
   tables -- it never drops or overwrites existing data.

There is no migration tool (e.g. Flask-Migrate/Alembic) wired up yet, so
schema changes after the first deploy would need to be applied manually
or by adding one.

## External source checking (optional)

Set `SERPAPI_API_KEY` to enable checking distinctive passages from the
uploaded text against a real web search (via SerpAPI). Without a key,
`utils/external_source_checker.py` returns
`{"status": "NOT_CONFIGURED", ...}` and the report says exactly that --
it never fakes an external check or silently skips it without telling
you. When configured, it only checks a couple of distinctive sentences
(not the whole document) against search-result *snippets*, so it's a
useful signal, not a full web-wide plagiarism scan.

## Security notes

- **Passwords**: hashed with Werkzeug (`generate_password_hash` /
  `check_password_hash`); never stored or logged in plain text.
- **Rate limiting**: Flask-Limiter caps login (10/min), registration
  (5/min), uploads (30/hour), and review-case/grading actions
  (30-60/hour), plus a 200/hour default across every other route --
  the actual defense against scripted brute-force login attempts and
  upload/API spam. Verified live: the 10th rapid login attempt within a
  minute returns `429 Too Many Requests`, not a 5th/10th/20th silent
  success. For a multi-worker/multi-dyno production deployment, set
  `RATELIMIT_STORAGE_URI` to a shared backend (e.g. Redis) so limits
  are enforced consistently across all workers -- the in-memory default
  only rate-limits per worker process.
- **Timing-safe login**: logging in with an email that doesn't exist
  takes the same amount of time as a wrong password for an email that
  does exist (a fixed dummy password hash is checked either way), so
  response timing can't be used to enumerate valid accounts.
- **CSRF**: every form is protected via Flask-WTF's `CSRFProtect`,
  including delete, re-analyze, case-creation, case-update, and grading
  actions.
- **Security headers** on every response: `Content-Security-Policy`
  (no inline scripts allowed -- all JS lives in `static/js/script.js`),
  `X-Frame-Options: DENY` (anti-clickjacking), `X-Content-Type-Options:
  nosniff`, `Referrer-Policy`, `Permissions-Policy`, and
  `Strict-Transport-Security` when running with secure cookies enabled.
- **Server-side validation on everything, always** -- every dropdown
  (work type, pass/fail, review status/priority/final decision) is
  re-validated against a fixed whitelist on the server regardless of
  what the client submits, every text field has an explicit
  server-side length cap (independent of any HTML `maxlength`
  attribute), and marks are checked for range *and* rejected if
  `inf`/`nan` is submitted (which `float()` would otherwise accept
  silently and corrupt any average computed from it). None of this
  depends on JavaScript running, a form field staying disabled, or any
  other client-side control -- editing the page in browser devtools
  and resubmitting only ever hits the same server-side checks a normal
  submission would.
- **CSV export is defused against formula/CSV injection**: any
  exported field starting with `=`, `+`, `-`, `@`, tab, or CR (the
  characters spreadsheet apps treat as the start of a formula) is
  prefixed with a leading `'` so Excel/Sheets/LibreOffice always treats
  it as literal text, never executes it.
- **External link scheme validation**: URLs returned by the optional
  external-source search are only ever rendered as clickable links if
  they start with `http://` or `https://` (checked both where the data
  is fetched and again in the template) -- this stops a
  `javascript:`/`data:` URL from a compromised or malicious search
  result becoming a click-to-execute link in the evidence table.
- **Secrets**: `SECRET_KEY`, `DATABASE_URL`, and `SERPAPI_API_KEY` all
  come from environment variables. Production config refuses to start
  without a real `SECRET_KEY`. No secrets are hardcoded or committed.
- **Debug mode**: controlled entirely by `FLASK_ENV`; production always
  runs with `debug=False`, and custom error pages
  (400/403/404/413/429/500) prevent Flask/Werkzeug tracebacks from
  reaching a real user. Failed file-extraction exceptions are logged
  server-side only -- the user sees a generic message, never internal
  exception text, file paths, or library details.
- **Session cookies**: `HttpOnly` and `SameSite=Lax` always; `Secure`
  (HTTPS-only) in production; idle sessions expire after 8 hours.
- **File uploads**: restricted to a fixed extension allowlist,
  filenames are sanitized (`secure_filename`) and stored under
  randomly-generated names (not the original filename) -- so uploaded
  content is never served back to a browser under a path an attacker
  could predict or link to directly, and there is no route that serves
  raw uploaded files at all. Upload size is capped at 10 MB
  (`MAX_CONTENT_LENGTH`).
- **Role-based access control**: a `teacher_required` decorator guards
  every functional route; student-role accounts get a 403, never a
  silent redirect loop or partial page.
- **SQL injection**: all queries go through SQLAlchemy's ORM / parameter
  binding -- no raw string-interpolated SQL anywhere in the codebase.
- **XSS**: Jinja2 auto-escapes all template output by default, and
  there is no use of the `|safe` filter or `Markup()` anywhere in the
  codebase that would bypass that escaping.
- **Access control**: uploaded work, review cases, and grades can only
  be viewed, updated, or deleted by the account that created them.

This is a portfolio/classroom-scale project, not an audited enterprise
system. Before any real institutional deployment, get it independently
reviewed -- in particular, put it behind HTTPS (required for the
`Secure` cookie flag and HSTS header above to have any effect), and
consider a Web Application Firewall for public internet exposure.

## Limitations

These are things the UI and this README say plainly, on purpose --
don't remove these caveats to make the tool sound more impressive than
it is.

**AI-assistance indicator** is a transparent heuristic, not a trained
AI-generated-text classifier. It looks at surface signals that correlate
loosely with AI-generated writing/code, but it can be wrong in both
directions, and it does **not** prove a student used an AI tool.

**Internal similarity** only compares against work already uploaded to
*this* system. It cannot catch plagiarism from a source that was never
uploaded here. Short or simple assignments can also show naturally high
similarity between honest, independent students -- always look at the
actual matched text before concluding anything.

**External source check** (when configured) only checks a couple of
distinctive sentences against search-result snippets from one provider.
It is not a comprehensive whole-document, whole-internet plagiarism
scan, and its absence (`NOT_CONFIGURED`) does not mean a document has no
external source.

**None of these three signals, alone or combined, are proof of academic
misconduct.** `overall_risk` is a triage aid to help a teacher decide
what to look at first. **The review case workflow exists to support a
human decision, not replace one** -- the tool proposes that a case be
opened; it never sets the case's status, priority, or final decision.

## Future improvements

- Flask-Migrate/Alembic for schema migrations
- Persistent object storage for uploaded files in production
- OCR support for scanned/image-only PDFs
- PDF export of an individual submission or review case
- A configurable weighting/threshold panel instead of fixed cutoffs
- Support for additional external search providers beyond SerpAPI
- Per-institution admin accounts that can see across all teachers' cases
