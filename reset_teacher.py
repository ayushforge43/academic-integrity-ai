"""
reset_teacher.py -- DEVELOPMENT / DEMO ONLY

Resets a demo account's password back to a known value. Useful when you
forget it while testing locally. Never run this against a production
database.

Set DEMO_TEACHER_EMAIL / DEMO_TEACHER_PASSWORD in your environment to
match whatever account you actually created with create_teacher.py or
seed_demo.py -- otherwise this looks for the same defaults they use.
"""

import os

from app import app
from models import db, User
from werkzeug.security import generate_password_hash

DEMO_EMAIL = os.environ.get("DEMO_TEACHER_EMAIL", "teacher@example.com").lower()
DEMO_PASSWORD = os.environ.get("DEMO_TEACHER_PASSWORD", "ChangeMe@123")

with app.app_context():

    teacher = User.query.filter_by(email=DEMO_EMAIL).first()

    if teacher:
        teacher.password = generate_password_hash(DEMO_PASSWORD)
        db.session.commit()

        print("================================")
        print("PASSWORD RESET SUCCESS")
        print("[DEV-ONLY DEMO ACCOUNT]")
        print(f"Email: {DEMO_EMAIL}")
        print(f"Password: {DEMO_PASSWORD}")
        print("================================")
    else:
        print(f"No account found for {DEMO_EMAIL}. Run create_teacher.py or seed_demo.py first.")
