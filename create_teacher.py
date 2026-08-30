"""Create/update a teacher account for local/demo use only.

Set DEMO_TEACHER_EMAIL and DEMO_TEACHER_PASSWORD in your environment if you
want credentials other than the safe local defaults. Never run this script
against a production database.
"""

import os

from app import app
from models import db, User
from werkzeug.security import generate_password_hash

IS_PRODUCTION = os.environ.get("FLASK_ENV", "development").lower() == "production"
if IS_PRODUCTION and os.environ.get("ALLOW_TEACHER_PROVISIONING") != "1":
    raise SystemExit(
        "Teacher provisioning is disabled in production. Set "
        "ALLOW_TEACHER_PROVISIONING=1 for a one-time controlled provisioning run."
    )

EMAIL = os.environ.get("DEMO_TEACHER_EMAIL", "teacher@example.com")
PASSWORD = os.environ.get("DEMO_TEACHER_PASSWORD", "ChangeMe@123")
if IS_PRODUCTION and (EMAIL == "teacher@example.com" or PASSWORD == "ChangeMe@123"):
    raise SystemExit("Set DEMO_TEACHER_EMAIL and DEMO_TEACHER_PASSWORD to non-default values in production.")

with app.app_context():
    teacher = User.query.filter_by(email=EMAIL.lower()).first()
    if teacher:
        teacher.password = generate_password_hash(PASSWORD)
        teacher.role = "teacher"
        teacher.name = teacher.name or "Teacher"
    else:
        teacher = User(
            name="Teacher",
            email=EMAIL.lower(),
            password=generate_password_hash(PASSWORD),
            role="teacher",
        )
        db.session.add(teacher)
    db.session.commit()

print("Teacher account ready for LOCAL/DEMO use.")
print(f"Email: {EMAIL}")
print(f"Password: {PASSWORD}")
