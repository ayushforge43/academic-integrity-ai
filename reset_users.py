"""
reset_users.py -- DEVELOPMENT / DEMO ONLY, DESTRUCTIVE

WARNING: this deletes EVERY account AND every uploaded work item /
analysis / source match in the database, then recreates a single demo
account. Only run this against a local/dev database you're happy to
wipe. Never run this against production.
"""

import os

from app import app, UPLOAD_DIR
from models import db, User, StudentWork, WorkAnalysis, SourceMatch, ReviewCase
from werkzeug.security import generate_password_hash

DEMO_EMAIL = os.environ.get("DEMO_TEACHER_EMAIL", "teacher@example.com").lower()
DEMO_PASSWORD = os.environ.get("DEMO_TEACHER_PASSWORD", "ChangeMe@123")

with app.app_context():

    confirm = input(
        "This will DELETE ALL ACCOUNTS AND ALL UPLOADED WORK in the "
        "current database. Type 'yes' to continue: "
    )

    if confirm.strip().lower() != "yes":
        print("Aborted. No changes made.")
        raise SystemExit(0)

    # Delete uploaded files from disk before wiping the DB rows that
    # reference them.
    for work in StudentWork.query.all():
        path = os.path.join(UPLOAD_DIR, work.stored_filename)
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass

    SourceMatch.query.delete()
    ReviewCase.query.delete()
    WorkAnalysis.query.delete()
    StudentWork.query.delete()
    User.query.delete()

    teacher = User(
        name="Teacher",
        email=DEMO_EMAIL,
        password=generate_password_hash(DEMO_PASSWORD),
        role="teacher"
    )

    db.session.add(teacher)
    db.session.commit()

    print()
    print("================================")
    print(" RESET SUCCESSFULLY")
    print("================================")
    print()
    print("[DEV-ONLY DEMO ACCOUNT]")
    print(f"Email: {DEMO_EMAIL}")
    print(f"Password: {DEMO_PASSWORD}")
    print()
