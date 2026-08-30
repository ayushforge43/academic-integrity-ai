from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin


db = SQLAlchemy()


# ============================================================
# User -- teacher/reviewer accounts do the real work here.
# A lightweight "student" role also exists ONLY so the platform
# can demonstrate role-based access control (a student account
# can log in but is blocked from every teacher/review route).
# Students never use this system to submit their own work --
# a teacher uploads a student's work on their behalf (the
# student's name/ID is just metadata on the upload, not tied to
# a student's own account).
# ============================================================

class User(UserMixin, db.Model):

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="teacher")  # teacher | student
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    @property
    def is_teacher(self):
        return self.role == "teacher"


# ============================================================
# StudentWork -- one uploaded file (assignment, research paper,
# project report, essay, or source code) and the text extracted
# from it.
# ============================================================

class StudentWork(db.Model):

    id = db.Column(db.Integer, primary_key=True)

    student_name = db.Column(db.String(150), nullable=False)
    student_identifier = db.Column(db.String(100), nullable=True)

    title = db.Column(db.String(250), nullable=False)
    work_type = db.Column(db.String(50), nullable=False)

    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False, unique=True)
    extracted_text = db.Column(db.Text, nullable=False)

    uploaded_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    uploaded_at = db.Column(db.DateTime, server_default=db.func.now())


# ============================================================
# WorkAnalysis -- the automated report for one StudentWork.
# Generated entirely by the tool the moment a file is uploaded
# (and can be re-run), never hand-edited by a teacher.
# ============================================================

class WorkAnalysis(db.Model):

    id = db.Column(db.Integer, primary_key=True)
    work_id = db.Column(db.Integer, db.ForeignKey("student_work.id"), nullable=False, unique=True)

    ai_score = db.Column(db.Float, default=0)
    ai_level = db.Column(db.String(20), default="LOW")  # LOW | MEDIUM | HIGH | CRITICAL
    ai_feedback = db.Column(db.Text, nullable=True)

    internal_similarity = db.Column(db.Float, default=0)
    internal_level = db.Column(db.String(20), default="LOW")  # LOW | MEDIUM | HIGH | CRITICAL
    compared_against_count = db.Column(db.Integer, default=0)

    external_status = db.Column(db.String(30), default="NOT_CONFIGURED")
    external_similarity = db.Column(db.Float, default=0)
    external_level = db.Column(db.String(20), default="LOW")  # LOW | MEDIUM | HIGH | CRITICAL

    # Overall risk is computed entirely by the tool as the worst of the
    # three signals above -- one of: LOW | MEDIUM | HIGH | CRITICAL.
    # It is a triage aid, never a verdict.
    overall_risk = db.Column(db.String(20), default="LOW")

    analyzed_at = db.Column(db.DateTime, server_default=db.func.now())


# ============================================================
# ReviewCase -- an optional, teacher-driven review WORKFLOW on
# top of the automated analysis above. The tool never sets the
# status or final_decision itself; it only proposes that a case
# be opened when a work's overall_risk is MEDIUM or above. All
# case fields here track a human review process, not a
# replacement for it.
# ============================================================

class ReviewCase(db.Model):

    id = db.Column(db.Integer, primary_key=True)
    work_id = db.Column(db.Integer, db.ForeignKey("student_work.id"), nullable=False, unique=True)
    teacher_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    status = db.Column(db.String(30), nullable=False, default="OPEN")
    # OPEN | IN_REVIEW | CLEARED | CONFIRMED_CONCERN

    priority = db.Column(db.String(20), nullable=False, default="NORMAL")
    # NORMAL | HIGH | CRITICAL

    teacher_notes = db.Column(db.Text, nullable=True)

    final_decision = db.Column(db.String(40), nullable=False, default="PENDING")
    # PENDING | NO_ACTION | WARNING | ACADEMIC_REVIEW_REQUIRED | CONFIRMED_CONCERN

    created_at = db.Column(db.DateTime, server_default=db.func.now())
    updated_at = db.Column(db.DateTime, server_default=db.func.now(), onupdate=db.func.now())


# ============================================================
# Grade -- a teacher-entered mark and pass/fail outcome for a
# StudentWork. This is entirely manual and independent of the
# automated integrity analysis above -- the tool never computes
# or suggests a grade. Every uploaded work can be graded, whether
# or not it was ever flagged for review.
# ============================================================

class Grade(db.Model):

    id = db.Column(db.Integer, primary_key=True)
    work_id = db.Column(db.Integer, db.ForeignKey("student_work.id"), nullable=False, unique=True)
    graded_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    marks_obtained = db.Column(db.Float, nullable=True)
    max_marks = db.Column(db.Float, nullable=False, default=100)

    pass_fail = db.Column(db.String(20), nullable=False, default="UNGRADED")
    # UNGRADED | PASS | FAIL

    grading_notes = db.Column(db.Text, nullable=True)

    graded_at = db.Column(db.DateTime, server_default=db.func.now(), onupdate=db.func.now())


# ============================================================
# SourceMatch -- individual internal or external matches found
# during analysis, shown as the evidence behind the scores above.
# ============================================================

class SourceMatch(db.Model):

    id = db.Column(db.Integer, primary_key=True)
    work_id = db.Column(db.Integer, db.ForeignKey("student_work.id"), nullable=False)

    source_type = db.Column(db.String(30), nullable=False)  # INTERNAL or EXTERNAL
    matched_work_id = db.Column(db.Integer, nullable=True)  # set for INTERNAL matches

    source_name = db.Column(db.String(255), nullable=False)
    source_url = db.Column(db.Text, nullable=True)
    similarity = db.Column(db.Float, default=0)
    details = db.Column(db.Text, nullable=True)
