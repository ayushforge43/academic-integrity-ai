"""
seed_demo.py -- DEVELOPMENT / DEMO ONLY

Seeds a local database with:
  - one demo teacher account (matches the spec's demo credentials)
  - one demo student account (to demonstrate role-based access control --
    it can log in, but every teacher/review route returns 403 for it)
  - two sample uploaded "works" that are similar to each other, so you
    can immediately see the internal-similarity check flag something
  - a review case opened on the flagged upload, so the review workflow
    has something to show right away

Safe to run more than once -- it updates existing demo records instead
of duplicating them. Never run this against a production database.
Credentials can be overridden with environment variables.

Run once after creating the database:
    python seed_demo.py
"""

import os
import uuid

from app import app, run_analysis, UPLOAD_DIR
from models import db, User, StudentWork, WorkAnalysis, ReviewCase
from werkzeug.security import generate_password_hash

if os.environ.get("FLASK_ENV", "development").lower() == "production":
    raise SystemExit("Refusing to seed demo data in production.")

DEMO_TEACHER_EMAIL = os.environ.get("DEMO_TEACHER_EMAIL", "teacher@example.com").lower()
DEMO_TEACHER_PASSWORD = os.environ.get("DEMO_TEACHER_PASSWORD", "ChangeMe@123")

DEMO_STUDENT_EMAIL = os.environ.get("DEMO_STUDENT_EMAIL", "student@example.com").lower()
DEMO_STUDENT_PASSWORD = os.environ.get("DEMO_STUDENT_PASSWORD", "Student@123")

SAMPLE_A = (
    "Machine learning is a branch of artificial intelligence that enables "
    "computers to learn patterns from data and make predictions without "
    "being explicitly programmed. Supervised learning uses labeled data "
    "to train a model, while unsupervised learning finds structure in "
    "unlabeled data. Applications include image recognition, spam "
    "filtering, and recommendation systems."
)

SAMPLE_B = (
    "Machine learning is a branch of artificial intelligence that allows "
    "computers to learn patterns from data and make predictions without "
    "being explicitly programmed for every case. Supervised learning "
    "relies on labeled examples to train a model, whereas unsupervised "
    "learning discovers structure in unlabeled data. Common applications "
    "include image recognition, spam filtering, and recommendation engines."
)

with app.app_context():

    os.makedirs(os.path.join(os.path.dirname(__file__), "instance"), exist_ok=True)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    db.create_all()

    # --------------------------------------------------------
    # Demo accounts
    # --------------------------------------------------------

    teacher = User.query.filter_by(email=DEMO_TEACHER_EMAIL).first()

    if not teacher:
        teacher = User(
            name="Demo Teacher",
            email=DEMO_TEACHER_EMAIL,
            password=generate_password_hash(DEMO_TEACHER_PASSWORD),
            role="teacher"
        )
        db.session.add(teacher)
        db.session.commit()
        print(f"Created demo teacher account: {DEMO_TEACHER_EMAIL}")
    else:
        teacher.password = generate_password_hash(DEMO_TEACHER_PASSWORD)
        teacher.role = "teacher"
        db.session.commit()
        print(f"Demo teacher account already existed, password reset: {DEMO_TEACHER_EMAIL}")

    student = User.query.filter_by(email=DEMO_STUDENT_EMAIL).first()

    if not student:
        student = User(
            name="Demo Student",
            email=DEMO_STUDENT_EMAIL,
            password=generate_password_hash(DEMO_STUDENT_PASSWORD),
            role="student"
        )
        db.session.add(student)
        db.session.commit()
        print(f"Created demo student account: {DEMO_STUDENT_EMAIL}")
    else:
        student.password = generate_password_hash(DEMO_STUDENT_PASSWORD)
        student.role = "student"
        db.session.commit()
        print(f"Demo student account already existed, password reset: {DEMO_STUDENT_EMAIL}")

    # --------------------------------------------------------
    # Sample works + a review case
    # --------------------------------------------------------

    work_b = StudentWork.query.filter_by(title="ML Overview Essay", student_name="Rahul Verma").first()

    if not work_b:

        created = []

        for name, ident, text in [
            ("Priya Sharma", "21CS010", SAMPLE_A),
            ("Rahul Verma", "21CS021", SAMPLE_B),
        ]:
            stored = f"{uuid.uuid4().hex}.txt"
            path = os.path.join(UPLOAD_DIR, stored)

            with open(path, "w", encoding="utf-8") as f:
                f.write(text)

            work = StudentWork(
                student_name=name,
                student_identifier=ident,
                title="ML Overview Essay",
                work_type="Essay",
                original_filename="essay.txt",
                stored_filename=stored,
                extracted_text=text,
                uploaded_by=teacher.id
            )
            db.session.add(work)
            db.session.commit()

            run_analysis(work)
            created.append(work)

        work_b = created[-1]

        print("Created 2 sample essays (deliberately similar to each other) with analysis.")

        analysis_b = WorkAnalysis.query.filter_by(work_id=work_b.id).first()

        if analysis_b and analysis_b.overall_risk in ("MEDIUM", "HIGH", "CRITICAL"):
            case = ReviewCase(
                work_id=work_b.id,
                teacher_id=teacher.id,
                status="OPEN",
                priority="HIGH" if analysis_b.overall_risk in ("HIGH", "CRITICAL") else "NORMAL",
                final_decision="PENDING"
            )
            db.session.add(case)
            db.session.commit()
            print("Opened a sample review case on the flagged essay.")

    else:
        print("Sample essays already exist.")

    print()
    print("[DEV-ONLY DEMO ACCOUNTS]")
    print(f"Teacher -- Email: {DEMO_TEACHER_EMAIL}  Password: {DEMO_TEACHER_PASSWORD}")
    print(f"Student -- Email: {DEMO_STUDENT_EMAIL}  Password: {DEMO_STUDENT_PASSWORD}")
    print("(the student account demonstrates RBAC -- it can log in but every")
    print(" teacher/review route returns a 403 for it)")
    print()
    print("Log in as the teacher, open the dashboard, and view 'ML Overview Essay'")
    print("for Rahul Verma to see the internal-similarity check and the sample")
    print("review case.")

