from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort,
    Response
)
from flask_login import (
    LoginManager,
    login_user,
    login_required,
    logout_user,
    current_user
)
from flask_wtf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
from datetime import datetime

import os
import io
import csv
import uuid
import logging

from models import db, User, StudentWork, WorkAnalysis, SourceMatch, ReviewCase, Grade
from utils.document_extractor import allowed_file, extract_text, clean_text
from utils.document_similarity import similarity as document_similarity, risk_level
from utils.document_ai_analyzer import analyze_text
from utils.external_source_checker import check_external_sources
from config import get_config


# ============================================================
# APP CONFIGURATION
#
# Behaviour is controlled by the FLASK_ENV environment variable:
#   FLASK_ENV=development (default) -> debug on, weak dev SECRET_KEY OK
#   FLASK_ENV=production            -> debug off, SECRET_KEY required
# See config.py for details.
# ============================================================

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")

# Risk levels ordered from least to most severe -- used to combine
# several signals into one overall risk, and to sort/filter.
RISK_ORDER = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]

REVIEW_STATUSES = ["OPEN", "IN_REVIEW", "CLEARED", "CONFIRMED_CONCERN"]
REVIEW_PRIORITIES = ["NORMAL", "HIGH", "CRITICAL"]
FINAL_DECISIONS = ["PENDING", "NO_ACTION", "WARNING", "ACADEMIC_REVIEW_REQUIRED", "CONFIRMED_CONCERN"]
PASS_FAIL_OPTIONS = ["UNGRADED", "PASS", "FAIL"]
WORK_TYPES = ["Assignment", "Essay", "Research Paper", "Project Report", "Source Code", "Other Academic Work"]

# Server-side length caps. These exist independently of anything in the
# HTML (maxlength attributes, disabled fields, JS validation, etc.) --
# a request can always be replayed with those client-side controls
# removed or edited via devtools, so every one of these is re-checked
# here regardless of what the browser sent.
MAX_NAME_LEN = 150
MAX_TITLE_LEN = 250
MAX_IDENTIFIER_LEN = 100
MAX_EMAIL_LEN = 120
MAX_PASSWORD_LEN = 128
MAX_NOTES_LEN = 5000

# Precomputed once at startup so every "no such account" login attempt
# still pays the same password-hashing cost as a real one (see the
# timing-attack comment in login() below).
_DUMMY_PASSWORD_HASH = generate_password_hash(uuid.uuid4().hex)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("academic_integrity_ai")

app = Flask(__name__)
app.config.from_object(get_config())

db.init_app(app)

# CSRF protection for every form on the site (login, register, upload,
# re-analyze, delete, review-case actions). Templates include
# {{ csrf_token() }} as a hidden field in every POST form.
csrf = CSRFProtect(app)

# Rate limiting -- the actual defense against scripted brute-force
# login attempts, mass account creation, and upload/API spam. Default
# storage is in-process memory, which is fine for a single-process
# deployment; for a multi-worker/multi-dyno production deployment, set
# RATELIMIT_STORAGE_URI to a shared backend (e.g. Redis) so limits are
# enforced consistently across all workers.
limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    default_limits=["200 per hour"],
    storage_uri=os.environ.get("RATELIMIT_STORAGE_URI", "memory://"),
)


# ============================================================
# SECURITY HEADERS
#
# Applied to every response. These are defense-in-depth on top of
# Jinja's auto-escaping (XSS) and CSRFProtect (CSRF) above -- they
# don't replace those, they back them up, and they stop a whole class
# of browser-level attacks (clickjacking, MIME-sniffing, leaking this
# site's URLs to third parties via the Referer header).
# ============================================================

@app.after_request
def set_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data:; "
        "script-src 'self'; "
        "frame-ancestors 'none'"
    )
    if app.config.get("SESSION_COOKIE_SECURE"):
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.template_filter("safe_http_url")
def safe_http_url_filter(url):
    """Template-side guard for any link built from external/third-party
    data (e.g. external search results): only ever render http(s) URLs
    as clickable links. This mirrors the same check already applied
    where the data is fetched (utils/external_source_checker.py) --
    defense in depth, so a future change to that module can't silently
    reintroduce a javascript:/data: URL into a clickable link."""
    if not url:
        return None
    lowered = str(url).strip().lower()
    if lowered.startswith("http://") or lowered.startswith("https://"):
        return url
    return None


# ============================================================
# LOGIN CONFIGURATION
# ============================================================

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to continue."
login_manager.login_message_category = "warning"


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def teacher_required(view):
    """Every functional route (dashboard, upload, review cases, export)
    requires a teacher-role account. Student-role accounts can still log
    in (to demonstrate role-based access control) but are blocked from
    every teacher page with a 403, never a silent redirect loop."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return login_manager.unauthorized()
        if not current_user.is_teacher:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


# ============================================================
# DATABASE
# ============================================================

with app.app_context():
    os.makedirs(os.path.join(BASE_DIR, "instance"), exist_ok=True)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    # create_all() only creates tables that don't already exist -- it
    # never drops or overwrites existing data, so this is safe to run
    # on every startup.
    db.create_all()


# ============================================================
# ERROR HANDLERS
#
# Render friendly pages instead of leaking Flask debug tracebacks,
# and are exercised by real error conditions (unknown routes,
# oversized uploads, uncaught exceptions).
# ============================================================

@app.errorhandler(400)
def bad_request(e):
    return render_template("errors.html", code=400, message="Bad request."), 400


@app.errorhandler(403)
def forbidden(e):
    return render_template("errors.html", code=403, message="You don't have permission to view this page."), 403


@app.errorhandler(404)
def not_found(e):
    return render_template("errors.html", code=404, message="That page doesn't exist."), 404


@app.errorhandler(413)
def too_large(e):
    return render_template("errors.html", code=413, message="That file is too large (10 MB limit)."), 413


@app.errorhandler(429)
def rate_limited(e):
    return render_template(
        "errors.html", code=429,
        message="Too many attempts. Please wait a moment and try again."
    ), 429


@app.errorhandler(500)
def server_error(e):
    db.session.rollback()
    return render_template("errors.html", code=500, message="Something went wrong on our end."), 500


# ============================================================
# HOME
# ============================================================

@app.route("/")
def index():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard") if current_user.is_teacher else url_for("restricted"))

    return render_template("index.html")


# ============================================================
# RESTRICTED -- shown to logged-in non-teacher (student) accounts
# instead of a confusing redirect loop.
# ============================================================

@app.route("/restricted")
@login_required
def restricted():

    if current_user.is_teacher:
        return redirect(url_for("dashboard"))

    return render_template("restricted.html")


# ============================================================
# LOGIN
# ============================================================

@app.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def login():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard") if current_user.is_teacher else url_for("restricted"))

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()[:MAX_EMAIL_LEN]
        password = request.form.get("password", "")[:MAX_PASSWORD_LEN]

        user = User.query.filter_by(email=email).first()

        # Always run a password-hash comparison, even when no account
        # exists for this email, using a fixed dummy hash. Skipping the
        # hash check entirely for unknown emails would make login
        # respond measurably faster for "no such account" than for
        # "wrong password" -- a timing side-channel that lets an
        # attacker enumerate which emails have accounts.
        stored_hash = user.password if user else _DUMMY_PASSWORD_HASH
        password_ok = check_password_hash(stored_hash, password)

        if user and password_ok:

            login_user(user)
            flash(f"Welcome back, {user.name}!", "success")

            return redirect(url_for("dashboard") if user.is_teacher else url_for("restricted"))

        flash("Invalid email or password.", "danger")

    return render_template("login.html")


# ============================================================
# REGISTER -- public self-registration always creates a TEACHER
# account. Student-role accounts exist only to demonstrate RBAC
# and are created by seed/admin scripts, never through this form.
# ============================================================

@app.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per minute")
def register():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard") if current_user.is_teacher else url_for("restricted"))

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or not email or not password:
            flash("Please fill all fields.", "danger")
            return render_template("register.html")

        if len(name) > MAX_NAME_LEN:
            flash(f"Name must be {MAX_NAME_LEN} characters or fewer.", "danger")
            return render_template("register.html")

        if len(email) > MAX_EMAIL_LEN:
            flash(f"Email must be {MAX_EMAIL_LEN} characters or fewer.", "danger")
            return render_template("register.html")

        if len(password) < 8:
            flash("Password must be at least 8 characters long.", "danger")
            return render_template("register.html")

        if len(password) > MAX_PASSWORD_LEN:
            flash(f"Password must be {MAX_PASSWORD_LEN} characters or fewer.", "danger")
            return render_template("register.html")

        existing_user = User.query.filter_by(email=email).first()

        if existing_user:
            flash("Email already exists. Please login.", "warning")
            return redirect(url_for("login"))

        user = User(
            name=name,
            email=email,
            password=generate_password_hash(password),
            role="teacher"
        )

        db.session.add(user)
        db.session.commit()

        flash("Account created. Please log in.", "success")

        return redirect(url_for("login"))

    return render_template("register.html")


# ============================================================
# LOGOUT
# ============================================================

@app.route("/logout")
@login_required
def logout():

    logout_user()
    flash("You have been logged out.", "success")

    return redirect(url_for("login"))


# ============================================================
# DASHBOARD -- stats, charts, and this teacher's uploaded work,
# with search / filter / sort. Works correctly with zero data.
# ============================================================

@app.route("/dashboard")
@teacher_required
def dashboard():

    query = StudentWork.query.filter_by(uploaded_by=current_user.id)

    q = request.args.get("q", "").strip()
    work_type = request.args.get("work_type", "").strip()
    risk = request.args.get("risk", "").strip().upper()
    review_status = request.args.get("review_status", "").strip().upper()
    grade_status = request.args.get("grade_status", "").strip().upper()
    sort = request.args.get("sort", "newest").strip()

    if q:
        like = f"%{q}%"
        query = query.filter(
            db.or_(
                StudentWork.student_name.ilike(like),
                StudentWork.student_identifier.ilike(like),
                StudentWork.title.ilike(like),
            )
        )

    if work_type:
        query = query.filter(StudentWork.work_type == work_type)

    works = query.all()

    rows = []
    for work in works:
        analysis = WorkAnalysis.query.filter_by(work_id=work.id).first()
        case = ReviewCase.query.filter_by(work_id=work.id).first()
        grade = Grade.query.filter_by(work_id=work.id).first()
        rows.append({"work": work, "analysis": analysis, "case": case, "grade": grade})

    # Filters that depend on the analysis/case/grade (applied in Python
    # since they span multiple tables and the dataset here is small/
    # per-teacher).
    if risk in RISK_ORDER:
        rows = [r for r in rows if r["analysis"] and r["analysis"].overall_risk == risk]

    if review_status:
        if review_status == "NONE":
            rows = [r for r in rows if not r["case"]]
        elif review_status in REVIEW_STATUSES:
            rows = [r for r in rows if r["case"] and r["case"].status == review_status]

    if grade_status in PASS_FAIL_OPTIONS:
        rows = [
            r for r in rows
            if (r["grade"].pass_fail if r["grade"] else "UNGRADED") == grade_status
        ]

    def risk_rank(row):
        a = row["analysis"]
        return RISK_ORDER.index(a.overall_risk) if a and a.overall_risk in RISK_ORDER else -1

    def marks_percent(row):
        g = row["grade"]
        if g and g.marks_obtained is not None and g.max_marks:
            return (g.marks_obtained / g.max_marks) * 100
        return -1

    if sort == "oldest":
        rows.sort(key=lambda r: r["work"].id)
    elif sort == "risk":
        rows.sort(key=risk_rank, reverse=True)
    elif sort == "similarity":
        rows.sort(key=lambda r: r["analysis"].internal_similarity if r["analysis"] else -1, reverse=True)
    elif sort == "ai":
        rows.sort(key=lambda r: r["analysis"].ai_score if r["analysis"] else -1, reverse=True)
    elif sort == "marks":
        rows.sort(key=marks_percent, reverse=True)
    elif sort == "name":
        rows.sort(key=lambda r: r["work"].student_name.lower())
    else:  # newest (default)
        rows.sort(key=lambda r: r["work"].id, reverse=True)

    # --------------------------------------------------------
    # Stats (computed over ALL of this teacher's work, not the
    # filtered/sorted subset above, so the numbers stay stable
    # while the person is filtering the table).
    # --------------------------------------------------------

    all_works = StudentWork.query.filter_by(uploaded_by=current_user.id).all()
    all_analyses = [
        WorkAnalysis.query.filter_by(work_id=w.id).first() for w in all_works
    ]
    all_analyses = [a for a in all_analyses if a]

    all_cases = ReviewCase.query.filter_by(teacher_id=current_user.id).all()

    all_grades = [
        Grade.query.filter_by(work_id=w.id).first() for w in all_works
    ]
    all_grades = [g for g in all_grades if g and g.pass_fail != "UNGRADED"]
    graded_with_marks = [g for g in all_grades if g.marks_obtained is not None and g.max_marks]

    risk_counts = {level: 0 for level in RISK_ORDER}
    for a in all_analyses:
        if a.overall_risk in risk_counts:
            risk_counts[a.overall_risk] += 1

    avg_marks_percent = (
        round(sum((g.marks_obtained / g.max_marks) * 100 for g in graded_with_marks) / len(graded_with_marks), 1)
        if graded_with_marks else None
    )

    stats = {
        "total_works": len(all_works),
        "total_analyzed": len(all_analyses),
        "open_cases": sum(1 for c in all_cases if c.status == "OPEN"),
        "in_review_cases": sum(1 for c in all_cases if c.status == "IN_REVIEW"),
        "high_risk_works": risk_counts["HIGH"],
        "critical_risk_works": risk_counts["CRITICAL"],
        "avg_ai_score": round(sum(a.ai_score for a in all_analyses) / len(all_analyses), 1) if all_analyses else 0,
        "avg_similarity": round(sum(a.internal_similarity for a in all_analyses) / len(all_analyses), 1) if all_analyses else 0,
        "risk_counts": risk_counts,
        "graded_count": len(all_grades),
        "passed_count": sum(1 for g in all_grades if g.pass_fail == "PASS"),
        "failed_count": sum(1 for g in all_grades if g.pass_fail == "FAIL"),
        "avg_marks_percent": avg_marks_percent,
    }

    recent_analyses = sorted(all_analyses, key=lambda a: a.analyzed_at or datetime.min, reverse=True)[:5]
    recent_cases = sorted(all_cases, key=lambda c: c.created_at or datetime.min, reverse=True)[:5]

    work_types = sorted({w.work_type for w in all_works})

    return render_template(
        "dashboard.html",
        rows=rows,
        stats=stats,
        recent_analyses=recent_analyses,
        recent_cases=recent_cases,
        work_types=work_types,
        filters={
            "q": q, "work_type": work_type, "risk": risk,
            "review_status": review_status, "grade_status": grade_status, "sort": sort
        },
        risk_levels=RISK_ORDER,
        review_statuses=REVIEW_STATUSES,
        pass_fail_options=PASS_FAIL_OPTIONS,
    )


# ============================================================
# UPLOAD -- teacher uploads a student's work. Analysis runs
# automatically and immediately; there is no separate manual
# step or case-tracking workflow for the analysis itself.
# ============================================================

@app.route("/upload", methods=["GET", "POST"])
@teacher_required
@limiter.limit("30 per hour")
def upload_work():

    if request.method == "POST":

        student_name = request.form.get("student_name", "").strip()
        student_identifier = request.form.get("student_identifier", "").strip()
        title = request.form.get("title", "").strip()
        work_type = request.form.get("work_type", "Assignment").strip()
        file = request.files.get("file")

        if not student_name or not title or not file or not file.filename:
            flash("Student name, title and a file are required.", "danger")
            return render_template("upload_work.html")

        # Server-side length caps -- never trust HTML maxlength attributes,
        # which can be edited or removed via devtools before submitting.
        if len(student_name) > MAX_NAME_LEN:
            flash(f"Student name must be {MAX_NAME_LEN} characters or fewer.", "danger")
            return render_template("upload_work.html")

        if len(student_identifier) > MAX_IDENTIFIER_LEN:
            flash(f"Student ID must be {MAX_IDENTIFIER_LEN} characters or fewer.", "danger")
            return render_template("upload_work.html")

        if len(title) > MAX_TITLE_LEN:
            flash(f"Title must be {MAX_TITLE_LEN} characters or fewer.", "danger")
            return render_template("upload_work.html")

        # The <select> only offers these options, but a request can always
        # be replayed with a different value, so re-check server-side too.
        if work_type not in WORK_TYPES:
            flash("Invalid work type.", "danger")
            return render_template("upload_work.html")

        if not allowed_file(file.filename):
            flash(
                "Unsupported file type. Use PDF, DOCX, TXT, PY, JAVA, "
                "CPP, C, JS, HTML, CSS or MD.",
                "danger"
            )
            return render_template("upload_work.html")

        # Derive the stored extension from the ORIGINAL filename (already
        # validated above by allowed_file), not from the secure_filename()
        # output -- secure_filename() can strip non-ASCII filenames down
        # to nothing, which would otherwise silently drop the extension.
        # secure_filename() is still used for the human-readable name we
        # store/display, with a safe fallback if it strips everything.
        ext = os.path.splitext(file.filename)[1].lower()
        original = secure_filename(file.filename) or f"upload{ext}"
        stored = f"{uuid.uuid4().hex}{ext}"
        path = os.path.join(UPLOAD_DIR, stored)

        file.save(path)

        try:
            text = clean_text(extract_text(path))
        except Exception:
            # Log the real exception for our own diagnostics, but never
            # show internal exception text/paths/library details to the
            # user -- that's an information-disclosure risk.
            logger.exception("Text extraction failed for upload %s", stored)
            try:
                os.remove(path)
            except OSError:
                pass
            flash(
                "Could not read this file. It may be corrupted, "
                "password-protected, or in an unsupported format.",
                "danger"
            )
            return render_template("upload_work.html")

        if len(text) < 20:
            try:
                os.remove(path)
            except OSError:
                pass
            flash(
                "Very little readable text was extracted. Scanned/image-only "
                "PDFs are not supported in this version.",
                "danger"
            )
            return render_template("upload_work.html")

        work = StudentWork(
            student_name=student_name,
            student_identifier=student_identifier or None,
            title=title,
            work_type=work_type,
            original_filename=original,
            stored_filename=stored,
            extracted_text=text,
            uploaded_by=current_user.id
        )

        db.session.add(work)
        db.session.commit()

        run_analysis(work)

        flash("Uploaded and analyzed automatically.", "success")

        return redirect(url_for("work_result", work_id=work.id))

    return render_template("upload_work.html")


# ============================================================
# ANALYSIS PIPELINE -- fully automated. Runs the AI-assistance
# indicator, compares against every other uploaded work in the
# system, and checks external sources if configured.
# ============================================================

def combine_risk(*levels):
    """Overall risk = the worst (highest) of several LOW/MEDIUM/HIGH/
    CRITICAL levels. Purely mechanical -- never hand-set."""

    ranked = [RISK_ORDER.index(l) for l in levels if l in RISK_ORDER]
    return RISK_ORDER[max(ranked)] if ranked else "LOW"


def run_analysis(work):
    """Compute (or recompute) the full academic-integrity evidence pack
    for one StudentWork. Always runs the whole pipeline itself -- there
    is no partial/manual mode, and it never sets a review case's status
    or final decision."""

    # Compare against EVERY other work already in the system (not just
    # this teacher's own uploads), so copying across classes/sections
    # is still caught.
    others = StudentWork.query.filter(StudentWork.id != work.id).all()

    internal_matches = []

    for other in others:
        score = document_similarity(work.extracted_text, other.extracted_text)
        internal_matches.append((score, other))

    internal_matches.sort(key=lambda pair: pair[0], reverse=True)
    best_internal = internal_matches[0][0] if internal_matches else 0.0

    ai = analyze_text(work.extracted_text)
    external = check_external_sources(work.extracted_text)

    external_similarity = max(
        (m["similarity"] for m in external["matches"]), default=0.0
    )
    external_level = risk_level(external_similarity) if external["status"] == "COMPLETED" else "LOW"

    # Wipe any previous analysis for this work before writing the new one.
    WorkAnalysis.query.filter_by(work_id=work.id).delete()
    SourceMatch.query.filter_by(work_id=work.id).delete()

    internal_level = risk_level(best_internal)

    analysis = WorkAnalysis(
        work_id=work.id,
        ai_score=ai["score"],
        ai_level=ai["level"],
        ai_feedback="\n".join(ai["signals"]),
        internal_similarity=best_internal,
        internal_level=internal_level,
        compared_against_count=len(others),
        external_status=external["status"],
        external_similarity=external_similarity,
        external_level=external_level,
        overall_risk=combine_risk(ai["level"], internal_level, external_level),
    )

    db.session.add(analysis)

    for score, other in internal_matches[:10]:
        if score <= 0:
            continue
        db.session.add(SourceMatch(
            work_id=work.id,
            source_type="INTERNAL",
            matched_work_id=other.id,
            source_name=f"{other.student_name} -- {other.title}",
            source_url=None,
            similarity=score,
            details=f"Compared against an uploaded {other.work_type.lower()}."
        ))

    for match in external["matches"]:
        db.session.add(SourceMatch(
            work_id=work.id,
            source_type="EXTERNAL",
            source_name=match["name"],
            source_url=match["url"],
            similarity=match["similarity"],
            details=match["details"]
        ))

    db.session.commit()

    return analysis


# ============================================================
# RE-RUN ANALYSIS -- recomputes the automated report (e.g. after
# more work has been uploaded to compare against). This is still
# the tool doing the work end-to-end; it is not a manual override
# of the result.
# ============================================================

@app.route("/work/<int:work_id>/reanalyze", methods=["POST"])
@teacher_required
@limiter.limit("30 per hour")
def reanalyze_work(work_id):

    work = db.session.get(StudentWork, work_id)

    if not work or work.uploaded_by != current_user.id:
        flash("Work not found or access denied.", "danger")
        return redirect(url_for("dashboard"))

    run_analysis(work)

    flash("Analysis re-run.", "success")

    return redirect(url_for("work_result", work_id=work.id))


# ============================================================
# RESULT -- the full automated evidence pack for one upload,
# plus its review case (if one has been opened).
# ============================================================

@app.route("/work/<int:work_id>")
@teacher_required
def work_result(work_id):

    work = db.session.get(StudentWork, work_id)

    if not work or work.uploaded_by != current_user.id:
        flash("Work not found or access denied.", "danger")
        return redirect(url_for("dashboard"))

    analysis = WorkAnalysis.query.filter_by(work_id=work.id).first()
    matches = SourceMatch.query.filter_by(work_id=work.id).order_by(
        SourceMatch.similarity.desc()
    ).all()
    case = ReviewCase.query.filter_by(work_id=work.id).first()
    grade = Grade.query.filter_by(work_id=work.id).first()

    can_open_case = (
        analysis is not None
        and analysis.overall_risk in ("MEDIUM", "HIGH", "CRITICAL")
        and case is None
    )

    return render_template(
        "analysis_result.html",
        work=work,
        analysis=analysis,
        matches=matches,
        case=case,
        can_open_case=can_open_case,
        grade=grade,
        pass_fail_options=PASS_FAIL_OPTIONS
    )


# ============================================================
# GRADE -- a teacher-entered mark and pass/fail outcome. Fully
# manual and independent of the automated analysis above; every
# uploaded work can be graded regardless of its risk level.
# ============================================================

@app.route("/work/<int:work_id>/grade", methods=["POST"])
@teacher_required
@limiter.limit("60 per hour")
def grade_work(work_id):

    work = db.session.get(StudentWork, work_id)

    if not work or work.uploaded_by != current_user.id:
        flash("Work not found or access denied.", "danger")
        return redirect(url_for("dashboard"))

    marks_raw = request.form.get("marks_obtained", "").strip()
    max_marks_raw = request.form.get("max_marks", "").strip()
    pass_fail = request.form.get("pass_fail", "UNGRADED").strip().upper()
    notes = request.form.get("grading_notes", "").strip()

    if pass_fail not in PASS_FAIL_OPTIONS:
        flash("Invalid pass/fail value.", "danger")
        return redirect(url_for("work_result", work_id=work.id))

    if len(notes) > MAX_NOTES_LEN:
        flash(f"Grading notes must be {MAX_NOTES_LEN} characters or fewer.", "danger")
        return redirect(url_for("work_result", work_id=work.id))

    def _parse_finite_float(raw):
        """float() accepts 'inf' and 'nan' as valid input, which would
        silently corrupt stored marks and any average computed from them
        without ever raising -- reject anything that isn't an ordinary
        finite number."""
        value = float(raw)
        if value != value or value in (float("inf"), float("-inf")):  # NaN check
            raise ValueError("not a finite number")
        return value

    try:
        max_marks = _parse_finite_float(max_marks_raw) if max_marks_raw else 100.0
        if max_marks <= 0 or max_marks > 100000:
            raise ValueError
    except ValueError:
        flash("Maximum marks must be a positive number (100000 or less).", "danger")
        return redirect(url_for("work_result", work_id=work.id))

    marks_obtained = None
    if marks_raw:
        try:
            marks_obtained = _parse_finite_float(marks_raw)
        except ValueError:
            flash("Marks obtained must be a number.", "danger")
            return redirect(url_for("work_result", work_id=work.id))

        if marks_obtained < 0 or marks_obtained > max_marks:
            flash(f"Marks obtained must be between 0 and {max_marks:g}.", "danger")
            return redirect(url_for("work_result", work_id=work.id))

    grade = Grade.query.filter_by(work_id=work.id).first()

    if not grade:
        grade = Grade(work_id=work.id, graded_by=current_user.id)
        db.session.add(grade)

    grade.graded_by = current_user.id
    grade.marks_obtained = marks_obtained
    grade.max_marks = max_marks
    grade.pass_fail = pass_fail
    grade.grading_notes = notes

    db.session.commit()

    flash("Grade saved.", "success")

    return redirect(url_for("work_result", work_id=work.id))


# ============================================================
# DELETE -- remove an uploaded work, its analysis, its review
# case, and its file.
# ============================================================

@app.route("/work/<int:work_id>/delete", methods=["POST"])
@teacher_required
@limiter.limit("60 per hour")
def delete_work(work_id):

    work = db.session.get(StudentWork, work_id)

    if not work or work.uploaded_by != current_user.id:
        flash("Work not found or access denied.", "danger")
        return redirect(url_for("dashboard"))

    WorkAnalysis.query.filter_by(work_id=work.id).delete()
    SourceMatch.query.filter_by(work_id=work.id).delete()
    ReviewCase.query.filter_by(work_id=work.id).delete()
    Grade.query.filter_by(work_id=work.id).delete()
    # Also drop any INTERNAL match rows on OTHER works that pointed at
    # this one, so deleted uploads don't linger as dangling references.
    SourceMatch.query.filter_by(matched_work_id=work.id).delete()

    file_path = os.path.join(UPLOAD_DIR, work.stored_filename)
    if os.path.exists(file_path):
        try:
            os.remove(file_path)
        except OSError:
            pass

    db.session.delete(work)
    db.session.commit()

    flash("Upload deleted.", "success")

    return redirect(url_for("dashboard"))


# ============================================================
# REVIEW CASES -- an optional, teacher-driven workflow layered
# on top of the automated analysis above. The tool proposes that
# a case be opened (risk MEDIUM+); it never sets status, priority,
# or final_decision itself. A teacher is never told the student is
# guilty -- every case starts at status=OPEN, final_decision=PENDING.
# ============================================================

@app.route("/work/<int:work_id>/create-case", methods=["POST"])
@teacher_required
@limiter.limit("30 per hour")
def create_review_case(work_id):

    work = db.session.get(StudentWork, work_id)

    if not work or work.uploaded_by != current_user.id:
        flash("Work not found or access denied.", "danger")
        return redirect(url_for("dashboard"))

    analysis = WorkAnalysis.query.filter_by(work_id=work.id).first()

    if not analysis or analysis.overall_risk not in ("MEDIUM", "HIGH", "CRITICAL"):
        flash("A review case can only be opened for work flagged MEDIUM risk or above.", "warning")
        return redirect(url_for("work_result", work_id=work.id))

    existing = ReviewCase.query.filter_by(work_id=work.id).first()
    if existing:
        flash("A review case already exists for this work.", "warning")
        return redirect(url_for("case_detail", case_id=existing.id))

    default_priority = "CRITICAL" if analysis.overall_risk == "CRITICAL" else (
        "HIGH" if analysis.overall_risk == "HIGH" else "NORMAL"
    )

    case = ReviewCase(
        work_id=work.id,
        teacher_id=current_user.id,
        status="OPEN",
        priority=default_priority,
        final_decision="PENDING"
    )

    db.session.add(case)
    db.session.commit()

    flash("Review case opened.", "success")

    return redirect(url_for("case_detail", case_id=case.id))


@app.route("/cases")
@teacher_required
def review_cases():

    query = ReviewCase.query.filter_by(teacher_id=current_user.id)

    status = request.args.get("status", "").strip().upper()
    priority = request.args.get("priority", "").strip().upper()

    if status in REVIEW_STATUSES:
        query = query.filter(ReviewCase.status == status)

    if priority in REVIEW_PRIORITIES:
        query = query.filter(ReviewCase.priority == priority)

    cases = query.order_by(ReviewCase.created_at.desc()).all()

    rows = []
    for case in cases:
        work = db.session.get(StudentWork, case.work_id)
        analysis = WorkAnalysis.query.filter_by(work_id=case.work_id).first()
        rows.append({"case": case, "work": work, "analysis": analysis})

    return render_template(
        "review_cases.html",
        rows=rows,
        statuses=REVIEW_STATUSES,
        priorities=REVIEW_PRIORITIES,
        filters={"status": status, "priority": priority}
    )


@app.route("/case/<int:case_id>", methods=["GET", "POST"])
@teacher_required
@limiter.limit("60 per hour", methods=["POST"])
def case_detail(case_id):

    case = db.session.get(ReviewCase, case_id)

    if not case or case.teacher_id != current_user.id:
        flash("Review case not found or access denied.", "danger")
        return redirect(url_for("review_cases"))

    work = db.session.get(StudentWork, case.work_id)
    analysis = WorkAnalysis.query.filter_by(work_id=case.work_id).first()
    matches = SourceMatch.query.filter_by(work_id=case.work_id).order_by(
        SourceMatch.similarity.desc()
    ).all()

    if request.method == "POST":

        status = request.form.get("status", "").strip().upper()
        priority = request.form.get("priority", "").strip().upper()
        final_decision = request.form.get("final_decision", "").strip().upper()
        notes = request.form.get("teacher_notes", "").strip()

        if status not in REVIEW_STATUSES:
            flash("Invalid status.", "danger")
            return redirect(url_for("case_detail", case_id=case.id))

        if priority not in REVIEW_PRIORITIES:
            flash("Invalid priority.", "danger")
            return redirect(url_for("case_detail", case_id=case.id))

        if final_decision not in FINAL_DECISIONS:
            flash("Invalid final decision.", "danger")
            return redirect(url_for("case_detail", case_id=case.id))

        if len(notes) > MAX_NOTES_LEN:
            flash(f"Teacher notes must be {MAX_NOTES_LEN} characters or fewer.", "danger")
            return redirect(url_for("case_detail", case_id=case.id))

        case.status = status
        case.priority = priority
        case.final_decision = final_decision
        case.teacher_notes = notes

        db.session.commit()

        flash("Review case updated.", "success")

        return redirect(url_for("case_detail", case_id=case.id))

    return render_template(
        "case_detail.html",
        case=case,
        work=work,
        analysis=analysis,
        matches=matches,
        statuses=REVIEW_STATUSES,
        priorities=REVIEW_PRIORITIES,
        final_decisions=FINAL_DECISIONS
    )


# ============================================================
# CSV EXPORT
# ============================================================

@app.route("/export/csv")
@teacher_required
def export_csv():

    def csv_safe(value):
        """Defuse CSV/formula injection: if a spreadsheet app (Excel,
        Google Sheets, LibreOffice) opens this export and a field starts
        with =, +, -, @, tab, or CR, it can be interpreted as a formula
        instead of plain text -- a well-known attack (a student's name
        or work title, both free-text fields a teacher typed based on
        what a student submitted, could be crafted maliciously). Prefix
        with a leading apostrophe so it's always treated as literal
        text, matching the standard mitigation for this vulnerability
        class."""

        text = str(value) if value is not None else ""
        if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
            return "'" + text
        return text

    works = StudentWork.query.filter_by(uploaded_by=current_user.id).order_by(StudentWork.id).all()

    buffer = io.StringIO()
    writer = csv.writer(buffer)

    writer.writerow([
        "Submission ID", "Student Name", "Student Identifier", "Work Title", "Work Type",
        "Upload Date", "AI Score", "AI Risk Level", "Internal Similarity", "External Similarity",
        "Overall Risk", "Review Status", "Priority", "Final Decision",
        "Marks Obtained", "Max Marks", "Pass/Fail"
    ])

    for work in works:
        analysis = WorkAnalysis.query.filter_by(work_id=work.id).first()
        case = ReviewCase.query.filter_by(work_id=work.id).first()
        grade = Grade.query.filter_by(work_id=work.id).first()

        writer.writerow([
            work.id,
            csv_safe(work.student_name),
            csv_safe(work.student_identifier or ""),
            csv_safe(work.title),
            csv_safe(work.work_type),
            work.uploaded_at.strftime("%Y-%m-%d %H:%M") if work.uploaded_at else "",
            analysis.ai_score if analysis else "",
            analysis.ai_level if analysis else "",
            analysis.internal_similarity if analysis else "",
            analysis.external_similarity if analysis else "",
            analysis.overall_risk if analysis else "NOT_ANALYZED",
            case.status if case else "NONE",
            case.priority if case else "",
            case.final_decision if case else "",
            grade.marks_obtained if grade and grade.marks_obtained is not None else "",
            grade.max_marks if grade else "",
            grade.pass_fail if grade else "UNGRADED",
        ])

    response = Response(buffer.getvalue(), mimetype="text/csv")
    response.headers["Content-Disposition"] = "attachment; filename=academic_integrity_export.csv"
    response.headers["X-Content-Type-Options"] = "nosniff"

    return response


# ============================================================
# HEALTH CHECK (used by Render)
# ============================================================

@app.route("/health")
@limiter.exempt
def health():
    return {"status": "running", "application": "Academic Integrity AI"}


# ============================================================
# RUN APPLICATION
# ============================================================

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    # Debug mode is controlled entirely by config.py / FLASK_ENV -- never
    # hardcoded on, so a production deploy can't accidentally leak
    # tracebacks or enable the interactive debugger.
    app.run(host="0.0.0.0", port=port, debug=app.config["DEBUG"])
