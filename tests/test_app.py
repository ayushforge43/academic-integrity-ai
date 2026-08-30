"""
tests/test_app.py
-------------------
Test suite for Academic Integrity AI. Run with:

    pytest

Uses an isolated in-memory SQLite database and a temp upload folder for
every test, and disables CSRF so form posts don't need a token -- this
does NOT mean CSRF is disabled in the real app; it's only turned off
for the test client's convenience.
"""

import io

import pytest

import app as app_module
from app import app as flask_app, limiter
from models import db, User, StudentWork, WorkAnalysis, SourceMatch, ReviewCase, Grade
from werkzeug.security import generate_password_hash


@pytest.fixture()
def app(tmp_path, monkeypatch):
    """Configure the app for testing: in-memory DB, CSRF off, an
    isolated temp upload folder, and a fresh schema for every test."""

    flask_app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        RATELIMIT_ENABLED=False,  # tests register/login/upload repeatedly in quick succession
    )
    limiter.reset()  # clear counters left over from any previous test

    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(app_module, "UPLOAD_DIR", str(upload_dir))

    with flask_app.app_context():
        db.drop_all()
        db.create_all()
        yield flask_app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def register(client, name, email, password):
    return client.post(
        "/register",
        data={"name": name, "email": email, "password": password},
        follow_redirects=True,
    )


def login(client, email, password):
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )


def make_student_account(app, name, email, password):
    """Create a student-role account directly (public /register always
    creates teachers -- student accounts exist only to demonstrate RBAC
    and are provisioned out-of-band, like seed_demo.py does)."""

    with app.app_context():
        user = User(
            name=name, email=email,
            password=generate_password_hash(password),
            role="student"
        )
        db.session.add(user)
        db.session.commit()


def upload(client, student_name, title, text, work_type="Essay", filename="work.txt", student_identifier=""):
    data = {
        "student_name": student_name,
        "student_identifier": student_identifier,
        "title": title,
        "work_type": work_type,
        "file": (io.BytesIO(text.encode("utf-8")), filename),
    }
    return client.post(
        "/upload",
        data=data,
        content_type="multipart/form-data",
        follow_redirects=True,
    )


LONG_TEXT_A = (
    "Machine learning is a branch of artificial intelligence that enables "
    "computers to learn patterns from data and make predictions without "
    "being explicitly programmed for every case. Supervised learning uses "
    "labeled examples to train a model, while unsupervised learning finds "
    "structure in unlabeled data. Typical applications include image "
    "recognition, spam filtering, and recommendation systems that suggest "
    "products or content based on past behaviour."
)

# Same content, reworded -- should still register meaningful similarity.
LONG_TEXT_B = (
    "Machine learning is a branch of artificial intelligence that allows "
    "computers to learn patterns from data and make predictions without "
    "being explicitly programmed for every situation. Supervised learning "
    "relies on labeled examples to train a model, whereas unsupervised "
    "learning discovers structure in unlabeled data. Common applications "
    "include image recognition, spam filtering, and recommendation engines "
    "that suggest products or content based on past behaviour."
)

UNRELATED_TEXT = (
    "The French Revolution began in 1789 and fundamentally reshaped French "
    "politics and society. It led to the abolition of the monarchy and the "
    "rise of radical political factions. Its causes included financial "
    "crisis, social inequality, and Enlightenment ideas about governance "
    "and the rights of citizens."
)

# A real ChatGPT-generated essay (the exact text a user reported as
# incorrectly scoring 0% AI-likelihood -- this is a regression test for
# that calibration bug: formulaic transitions, a formulaic "In
# conclusion" closer, comma-separated listing patterns, and unusually
# consistent sentence length should all be picked up).
AI_GENERATED_DOCKER_ESSAY = (
    "Docker is a popular platform that helps developers build, package, and run applications in "
    "containers. A container is a lightweight environment that contains everything an application needs "
    "to run, including the application code, libraries, dependencies, and configuration files. Docker "
    "makes it easier to develop and deploy applications because the same container can run "
    "consistently on different systems.\n\n"
    "Before Docker, developers often faced the problem of applications working properly on one "
    "computer but failing on another. This happened because different computers could have different "
    "operating systems, software versions, or dependencies. Docker solves this problem by packaging "
    "the application and its required environment together in a container. As a result, developers can "
    "follow the principle of \"build once, run anywhere.\"\n\n"
    "One of the main components of Docker is the Docker image. A Docker image is a template that "
    "contains the instructions and files needed to create a container. Developers can create images "
    "using a file called a Dockerfile. A Dockerfile contains commands that tell Docker how to build the "
    "application environment. When an image is executed, it creates a Docker container.\n\n"
    "Docker containers are lightweight and start much faster than traditional virtual machines. Virtual "
    "machines require a complete operating system for each environment, while containers share the "
    "host system's operating system kernel. This makes containers more efficient and allows multiple "
    "applications to run on the same system with fewer resources.\n\n"
    "Docker is also useful in modern software development and DevOps. It helps development and "
    "operations teams use the same application environment, reducing deployment problems. Docker "
    "can be combined with tools such as Kubernetes to manage large numbers of containers. It is also "
    "commonly used in cloud computing and Continuous Integration and Continuous Deployment "
    "(CI/CD) processes.\n\n"
    "Docker provides several important benefits, including portability, scalability, consistency, and "
    "efficient resource usage. Developers can easily share Docker images with other team members "
    "and deploy applications on different platforms. Docker Hub also provides a platform where "
    "developers can find and share pre-built container images.\n\n"
    "However, Docker also has some challenges. Developers need to understand container security, "
    "networking, storage, and image management. Poorly configured containers can create security "
    "risks. Therefore, it is important to follow best practices and regularly update Docker images and "
    "dependencies.\n\n"
    "In conclusion, Docker has become an important technology in modern software development. It "
    "simplifies the process of developing, testing, and deploying applications by using containers. Its "
    "portability, speed, and efficiency make it useful for individual developers, startups, and large "
    "organizations. As cloud computing and DevOps continue to grow, Docker will remain an important "
    "tool for building and managing modern applications."
)


# ============================================================
# APP STARTUP
# ============================================================

def test_app_starts_and_home_page_loads(client):
    response = client.get("/")
    assert response.status_code == 200


def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json()["status"] == "running"


# ============================================================
# REGISTRATION / LOGIN
# ============================================================

def test_registration_creates_teacher_with_hashed_password(app, client):
    register(client, "Alice", "alice@test.com", "password123")

    with app.app_context():
        user = User.query.filter_by(email="alice@test.com").first()
        assert user is not None
        assert user.password != "password123"
        assert user.role == "teacher"


def test_duplicate_registration_is_rejected(client):
    register(client, "Alice", "alice@test.com", "password123")
    response = register(client, "Alice Again", "alice@test.com", "otherpass")
    assert b"already exists" in response.data.lower()


def test_login_success(client):
    register(client, "Bob", "bob@test.com", "password123")
    response = login(client, "bob@test.com", "password123")
    assert response.status_code == 200
    assert b"dashboard" in response.data.lower()


def test_login_failure_shows_friendly_error(client):
    register(client, "Bob", "bob@test.com", "password123")
    response = login(client, "bob@test.com", "wrongpassword")
    assert b"invalid email or password" in response.data.lower()


def test_unauthorized_routes_are_protected(client):
    for path in ["/dashboard", "/upload", "/cases", "/export/csv"]:
        response = client.get(path, follow_redirects=True)
        assert b"log in" in response.data.lower()


# ============================================================
# ROLE-BASED ACCESS CONTROL
# ============================================================

def test_student_account_blocked_from_teacher_routes(app, client):
    make_student_account(app, "Stu", "stu@test.com", "password123")
    login(client, "stu@test.com", "password123")

    for path in ["/dashboard", "/upload", "/cases", "/export/csv"]:
        response = client.get(path)
        assert response.status_code == 403


def test_student_login_lands_on_restricted_page(app, client):
    make_student_account(app, "Stu2", "stu2@test.com", "password123")
    response = login(client, "stu2@test.com", "password123")
    assert b"restricted" in response.data.lower() or b"student account" in response.data.lower()


# ============================================================
# UPLOAD + AUTOMATIC ANALYSIS
# ============================================================

def test_upload_runs_analysis_automatically(app, client):
    register(client, "Teacher1", "t1@test.com", "password123")
    login(client, "t1@test.com", "password123")

    response = upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)
    assert response.status_code == 200

    with app.app_context():
        work = StudentWork.query.filter_by(title="ML Essay").first()
        assert work is not None
        analysis = WorkAnalysis.query.filter_by(work_id=work.id).first()
        assert analysis is not None
        assert analysis.overall_risk in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}


def test_unsupported_file_type_is_rejected(client):
    register(client, "Teacher2", "t2@test.com", "password123")
    login(client, "t2@test.com", "password123")
    response = upload(client, "Someone", "Bad File", "hello world " * 10, filename="malware.exe")
    assert b"unsupported file type" in response.data.lower()


def test_too_short_extracted_text_is_rejected(client):
    register(client, "Teacher3", "t3@test.com", "password123")
    login(client, "t3@test.com", "password123")
    response = upload(client, "Someone", "Tiny File", "hi", filename="tiny.txt")
    assert b"very little readable text" in response.data.lower()


def test_extraction_failure_shows_friendly_error_not_a_crash(client):
    register(client, "Teacher3b", "t3b@test.com", "password123")
    login(client, "t3b@test.com", "password123")
    # A .pdf extension with content that isn't a real PDF should fail
    # extraction gracefully rather than crashing the app.
    response = upload(client, "Someone", "Broken PDF", "not a real pdf file", filename="broken.pdf")
    assert response.status_code == 200
    assert b"could not read this file" in response.data.lower() or b"very little readable text" in response.data.lower()


# ============================================================
# INTERNAL SIMILARITY + RISK LEVELS
# ============================================================

def test_similar_work_from_different_students_is_flagged(app, client):
    register(client, "Teacher5", "t5@test.com", "password123")
    login(client, "t5@test.com", "password123")

    upload(client, "Priya Sharma", "ML Essay A", LONG_TEXT_A)
    upload(client, "Rahul Verma", "ML Essay B", LONG_TEXT_B)

    with app.app_context():
        work_b = StudentWork.query.filter_by(title="ML Essay B").first()
        analysis_b = WorkAnalysis.query.filter_by(work_id=work_b.id).first()

        assert analysis_b.compared_against_count == 1
        assert analysis_b.internal_similarity > 40
        assert analysis_b.internal_level in {"MEDIUM", "HIGH", "CRITICAL"}
        assert analysis_b.overall_risk in {"MEDIUM", "HIGH", "CRITICAL"}

        match = SourceMatch.query.filter_by(work_id=work_b.id, source_type="INTERNAL").first()
        assert match is not None
        assert "Priya Sharma" in match.source_name


def test_unrelated_work_is_not_flagged_as_similar(app, client):
    register(client, "Teacher6", "t6@test.com", "password123")
    login(client, "t6@test.com", "password123")

    upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)
    upload(client, "Someone Else", "History Essay", UNRELATED_TEXT)

    with app.app_context():
        work = StudentWork.query.filter_by(title="History Essay").first()
        analysis = WorkAnalysis.query.filter_by(work_id=work.id).first()
        assert analysis.internal_similarity < 40
        assert analysis.internal_level == "LOW"


def test_ai_indicator_shows_meaningful_variation(app, client):
    """The AI-assistance score must not always land on LOW -- formulaic,
    uniform, low-vocabulary-diversity text should score higher."""

    register(client, "Teacher5b", "t5b@test.com", "password123")
    login(client, "t5b@test.com", "password123")

    formulaic_text = (
        "In conclusion, it is important to note that technology matters. "
        "Furthermore, it is important to note that technology matters. "
        "Moreover, it is important to note that technology matters a lot. "
        "In conclusion, it is important to note that technology matters. "
        "Overall, it is important to note that technology matters here."
    ) * 3

    response = upload(client, "Test Student", "Formulaic Essay", formulaic_text)
    assert response.status_code == 200

    with app.app_context():
        work = StudentWork.query.filter_by(title="Formulaic Essay").first()
        analysis = WorkAnalysis.query.filter_by(work_id=work.id).first()
        assert analysis.ai_score > 0
        assert analysis.ai_level in {"MEDIUM", "HIGH", "CRITICAL"}


def test_real_ai_generated_essay_is_not_scored_zero(app, client):
    """Regression test for a reported bug: a real ChatGPT-generated essay
    about Docker scored a flat 0% because several thresholds were
    calibrated for a different style of AI writing than GPT actually
    produces (e.g. it required an inconsistent style shift instead of
    detecting GPT's unusually *consistent* sentence pacing). This essay
    must now score above zero and land at least MEDIUM."""

    register(client, "Teacher5c", "t5c@test.com", "password123")
    login(client, "t5c@test.com", "password123")

    response = upload(client, "Real Student", "Docker Essay", AI_GENERATED_DOCKER_ESSAY)
    assert response.status_code == 200

    with app.app_context():
        work = StudentWork.query.filter_by(title="Docker Essay").first()
        analysis = WorkAnalysis.query.filter_by(work_id=work.id).first()
        assert analysis.ai_score > 0, "AI-generated essay must not score a flat 0%"
        assert analysis.ai_level in {"MEDIUM", "HIGH", "CRITICAL"}


def test_casual_human_writing_stays_low(app, client):
    """Guard against over-correcting: genuinely informal, varied human
    writing should NOT get swept up by the same signals."""

    register(client, "Teacher5d", "t5d@test.com", "password123")
    login(client, "t5d@test.com", "password123")

    casual_text = (
        "so docker was honestly kind of confusing at first ngl. basically its like a box "
        "that has your app and everything it needs to run so it doesnt break when you move it "
        "to another computer!! i had SO many issues before with my flask app working on my "
        "laptop but breaking on my friends pc lol, turns out it was a python version thing. "
        "anyway you write this weird file called a Dockerfile and it builds an image then you "
        "run that to get a container (still not 100% sure why they picked those names tbh). "
        "the professor said we HAVE to use it for the final project so i guess ill figure it out. "
        "kubernetes is apparently the next thing after this which sounds even more confusing lmao. "
        "will update this doc once i actually get it working, right now im stuck on some "
        "networking error that makes zero sense to me."
    )

    response = upload(client, "Real Student 2", "Casual Docker Notes", casual_text)
    assert response.status_code == 200

    with app.app_context():
        work = StudentWork.query.filter_by(title="Casual Docker Notes").first()
        analysis = WorkAnalysis.query.filter_by(work_id=work.id).first()
        assert analysis.ai_level == "LOW"


# ============================================================
# DASHBOARD + ACCESS CONTROL
# ============================================================

def test_dashboard_works_with_zero_data(client):
    register(client, "TeacherEmpty", "empty@test.com", "password123")
    login(client, "empty@test.com", "password123")

    response = client.get("/dashboard")
    assert response.status_code == 200
    assert b"no student work uploaded yet" in response.data.lower()


def test_dashboard_shows_own_uploads(client):
    register(client, "Teacher7", "t7@test.com", "password123")
    login(client, "t7@test.com", "password123")
    upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)

    response = client.get("/dashboard")
    assert b"ML Essay" in response.data


def test_teacher_cannot_view_another_teachers_work(app, client):
    register(client, "Owner", "owner@test.com", "password123")
    login(client, "owner@test.com", "password123")
    upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)

    with app.app_context():
        work = StudentWork.query.first()
        work_id = work.id

    client.get("/logout")

    register(client, "Intruder", "intruder@test.com", "password123")
    login(client, "intruder@test.com", "password123")

    response = client.get(f"/work/{work_id}", follow_redirects=True)
    assert b"access denied" in response.data.lower()


def test_invalid_work_id_handled_gracefully(client):
    register(client, "Teacher8", "t8@test.com", "password123")
    login(client, "t8@test.com", "password123")

    response = client.get("/work/999999", follow_redirects=True)
    assert response.status_code == 200
    assert b"not found" in response.data.lower()


# ============================================================
# RE-ANALYZE + DELETE
# ============================================================

def test_reanalyze_recomputes_the_report(app, client):
    register(client, "Teacher9", "t9@test.com", "password123")
    login(client, "t9@test.com", "password123")
    upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)

    with app.app_context():
        work_id = StudentWork.query.first().id

    response = client.post(f"/work/{work_id}/reanalyze", follow_redirects=True)
    assert response.status_code == 200

    with app.app_context():
        assert WorkAnalysis.query.filter_by(work_id=work_id).count() == 1


def test_delete_removes_work_analysis_and_case(app, client):
    register(client, "Teacher10", "t10@test.com", "password123")
    login(client, "t10@test.com", "password123")

    upload(client, "Priya Sharma", "ML Essay A", LONG_TEXT_A)
    upload(client, "Rahul Verma", "ML Essay B", LONG_TEXT_B)

    with app.app_context():
        work_b = StudentWork.query.filter_by(title="ML Essay B").first()
        work_b_id = work_b.id

    client.post(f"/work/{work_b_id}/create-case", follow_redirects=True)

    response = client.post(f"/work/{work_b_id}/delete", follow_redirects=True)
    assert response.status_code == 200

    with app.app_context():
        assert db.session.get(StudentWork, work_b_id) is None
        assert WorkAnalysis.query.filter_by(work_id=work_b_id).count() == 0
        assert ReviewCase.query.filter_by(work_id=work_b_id).count() == 0


# ============================================================
# REVIEW CASE WORKFLOW
# ============================================================

def test_review_case_can_be_created_for_flagged_work(app, client):
    register(client, "Teacher11", "t11@test.com", "password123")
    login(client, "t11@test.com", "password123")

    upload(client, "Priya Sharma", "ML Essay A", LONG_TEXT_A)
    response = upload(client, "Rahul Verma", "ML Essay B", LONG_TEXT_B)
    assert b"open a review case" in response.data.lower()

    with app.app_context():
        work_b_id = StudentWork.query.filter_by(title="ML Essay B").first().id

    response = client.post(f"/work/{work_b_id}/create-case", follow_redirects=True)
    assert response.status_code == 200

    with app.app_context():
        case = ReviewCase.query.filter_by(work_id=work_b_id).first()
        assert case is not None
        # A newly opened case never pre-judges the student.
        assert case.status == "OPEN"
        assert case.final_decision == "PENDING"


def test_cannot_open_case_for_low_risk_work(app, client):
    register(client, "Teacher12", "t12@test.com", "password123")
    login(client, "t12@test.com", "password123")

    upload(client, "Solo Student", "Unique Essay", UNRELATED_TEXT)

    with app.app_context():
        work_id = StudentWork.query.first().id

    response = client.post(f"/work/{work_id}/create-case", follow_redirects=True)
    assert response.status_code == 200

    with app.app_context():
        assert ReviewCase.query.filter_by(work_id=work_id).count() == 0


def test_review_case_can_be_updated(app, client):
    register(client, "Teacher13", "t13@test.com", "password123")
    login(client, "t13@test.com", "password123")

    upload(client, "Priya Sharma", "ML Essay A", LONG_TEXT_A)
    upload(client, "Rahul Verma", "ML Essay B", LONG_TEXT_B)

    with app.app_context():
        work_b_id = StudentWork.query.filter_by(title="ML Essay B").first().id

    client.post(f"/work/{work_b_id}/create-case", follow_redirects=True)

    with app.app_context():
        case_id = ReviewCase.query.filter_by(work_id=work_b_id).first().id

    response = client.post(
        f"/case/{case_id}",
        data={
            "status": "CLEARED",
            "priority": "NORMAL",
            "final_decision": "NO_ACTION",
            "teacher_notes": "Talked to both students -- independently written, coincidental overlap.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        case = db.session.get(ReviewCase, case_id)
        assert case.status == "CLEARED"
        assert case.final_decision == "NO_ACTION"
        assert "coincidental" in case.teacher_notes


def test_review_cases_list_and_filters(app, client):
    register(client, "Teacher14", "t14@test.com", "password123")
    login(client, "t14@test.com", "password123")

    upload(client, "Priya Sharma", "ML Essay A", LONG_TEXT_A)
    upload(client, "Rahul Verma", "ML Essay B", LONG_TEXT_B)

    with app.app_context():
        work_b_id = StudentWork.query.filter_by(title="ML Essay B").first().id

    client.post(f"/work/{work_b_id}/create-case", follow_redirects=True)

    response = client.get("/cases")
    assert response.status_code == 200
    assert b"ML Essay B" in response.data

    response = client.get("/cases?status=OPEN")
    assert b"ML Essay B" in response.data

    response = client.get("/cases?status=CLEARED")
    assert b"ML Essay B" not in response.data


def test_review_case_ownership_is_enforced(app, client):
    register(client, "Owner2", "owner2@test.com", "password123")
    login(client, "owner2@test.com", "password123")
    upload(client, "Priya Sharma", "ML Essay A", LONG_TEXT_A)
    upload(client, "Rahul Verma", "ML Essay B", LONG_TEXT_B)

    with app.app_context():
        work_b_id = StudentWork.query.filter_by(title="ML Essay B").first().id

    client.post(f"/work/{work_b_id}/create-case", follow_redirects=True)

    with app.app_context():
        case_id = ReviewCase.query.filter_by(work_id=work_b_id).first().id

    client.get("/logout")

    register(client, "Intruder2", "intruder2@test.com", "password123")
    login(client, "intruder2@test.com", "password123")

    response = client.get(f"/case/{case_id}", follow_redirects=True)
    assert b"access denied" in response.data.lower()


# ============================================================
# GRADING (marks + pass/fail)
# ============================================================

def test_grade_can_be_saved_with_marks_and_pass_fail(app, client):
    register(client, "Teacher17", "t17@test.com", "password123")
    login(client, "t17@test.com", "password123")
    upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)

    with app.app_context():
        work_id = StudentWork.query.first().id

    response = client.post(
        f"/work/{work_id}/grade",
        data={
            "marks_obtained": "78",
            "max_marks": "100",
            "pass_fail": "PASS",
            "grading_notes": "Solid understanding, minor gaps in the conclusion.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Grade saved" in response.data

    with app.app_context():
        grade = Grade.query.filter_by(work_id=work_id).first()
        assert grade is not None
        assert grade.marks_obtained == 78
        assert grade.max_marks == 100
        assert grade.pass_fail == "PASS"
        assert "Solid understanding" in grade.grading_notes


def test_grade_can_be_updated_not_duplicated(app, client):
    register(client, "Teacher18", "t18@test.com", "password123")
    login(client, "t18@test.com", "password123")
    upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)

    with app.app_context():
        work_id = StudentWork.query.first().id

    client.post(f"/work/{work_id}/grade", data={
        "marks_obtained": "50", "max_marks": "100", "pass_fail": "FAIL", "grading_notes": "",
    })
    client.post(f"/work/{work_id}/grade", data={
        "marks_obtained": "85", "max_marks": "100", "pass_fail": "PASS", "grading_notes": "Resubmission accepted.",
    })

    with app.app_context():
        grades = Grade.query.filter_by(work_id=work_id).all()
        assert len(grades) == 1
        assert grades[0].marks_obtained == 85
        assert grades[0].pass_fail == "PASS"


def test_grading_works_on_low_risk_ungraded_work_too(app, client):
    """Grading must be available on every upload, not just flagged ones."""

    register(client, "Teacher19", "t19@test.com", "password123")
    login(client, "t19@test.com", "password123")
    upload(client, "Solo Student", "Unique Essay", UNRELATED_TEXT)

    with app.app_context():
        work = StudentWork.query.first()
        work_id = work.id
        analysis = WorkAnalysis.query.filter_by(work_id=work_id).first()
        assert analysis.overall_risk == "LOW"

    response = client.get(f"/work/{work_id}")
    assert b"Marks &amp; pass/fail" in response.data or b"pass/fail" in response.data.lower()

    response = client.post(
        f"/work/{work_id}/grade",
        data={"marks_obtained": "92", "max_marks": "100", "pass_fail": "PASS", "grading_notes": ""},
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        grade = Grade.query.filter_by(work_id=work_id).first()
        assert grade.pass_fail == "PASS"


def test_marks_out_of_range_are_rejected(app, client):
    register(client, "Teacher20", "t20@test.com", "password123")
    login(client, "t20@test.com", "password123")
    upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)

    with app.app_context():
        work_id = StudentWork.query.first().id

    response = client.post(
        f"/work/{work_id}/grade",
        data={"marks_obtained": "150", "max_marks": "100", "pass_fail": "PASS", "grading_notes": ""},
        follow_redirects=True,
    )
    assert b"must be between" in response.data.lower()

    with app.app_context():
        assert Grade.query.filter_by(work_id=work_id).count() == 0


def test_grade_without_marks_can_still_be_pass_fail_only(app, client):
    register(client, "Teacher21", "t21@test.com", "password123")
    login(client, "t21@test.com", "password123")
    upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)

    with app.app_context():
        work_id = StudentWork.query.first().id

    response = client.post(
        f"/work/{work_id}/grade",
        data={"marks_obtained": "", "max_marks": "100", "pass_fail": "FAIL", "grading_notes": "Did not meet requirements."},
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        grade = Grade.query.filter_by(work_id=work_id).first()
        assert grade.marks_obtained is None
        assert grade.pass_fail == "FAIL"


def test_delete_work_also_removes_grade(app, client):
    register(client, "Teacher22", "t22@test.com", "password123")
    login(client, "t22@test.com", "password123")
    upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)

    with app.app_context():
        work_id = StudentWork.query.first().id

    client.post(f"/work/{work_id}/grade", data={
        "marks_obtained": "60", "max_marks": "100", "pass_fail": "PASS", "grading_notes": "",
    })
    client.post(f"/work/{work_id}/delete", follow_redirects=True)

    with app.app_context():
        assert Grade.query.filter_by(work_id=work_id).count() == 0


def test_dashboard_shows_grade_and_filters_by_it(app, client):
    register(client, "Teacher23", "t23@test.com", "password123")
    login(client, "t23@test.com", "password123")
    upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)

    with app.app_context():
        work_id = StudentWork.query.first().id

    client.post(f"/work/{work_id}/grade", data={
        "marks_obtained": "88", "max_marks": "100", "pass_fail": "PASS", "grading_notes": "",
    })

    response = client.get("/dashboard")
    assert b"PASS" in response.data

    response = client.get("/dashboard?grade_status=PASS")
    assert b"ML Essay" in response.data

    response = client.get("/dashboard?grade_status=FAIL")
    assert b"ML Essay" not in response.data


def test_csv_export_includes_grades(app, client):
    register(client, "Teacher24", "t24@test.com", "password123")
    login(client, "t24@test.com", "password123")
    upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)

    with app.app_context():
        work_id = StudentWork.query.first().id

    client.post(f"/work/{work_id}/grade", data={
        "marks_obtained": "91", "max_marks": "100", "pass_fail": "PASS", "grading_notes": "",
    })

    response = client.get("/export/csv")
    body = response.data.decode("utf-8")
    assert "Marks Obtained" in body
    assert "Pass/Fail" in body
    assert "91.0" in body
    assert "PASS" in body


def test_student_cannot_grade_work(app, client):
    register(client, "Owner3", "owner3@test.com", "password123")
    login(client, "owner3@test.com", "password123")
    upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)

    with app.app_context():
        work_id = StudentWork.query.first().id

    client.get("/logout")
    make_student_account(app, "Stu3", "stu3@test.com", "password123")
    login(client, "stu3@test.com", "password123")

    response = client.post(f"/work/{work_id}/grade", data={
        "marks_obtained": "100", "max_marks": "100", "pass_fail": "PASS", "grading_notes": "",
    })
    assert response.status_code == 403


# ============================================================
# CSV EXPORT
# ============================================================

def test_csv_export_works(app, client):
    register(client, "Teacher15", "t15@test.com", "password123")
    login(client, "t15@test.com", "password123")
    upload(client, "Priya Sharma", "ML Essay", LONG_TEXT_A)

    response = client.get("/export/csv")
    assert response.status_code == 200
    assert response.mimetype == "text/csv"

    body = response.data.decode("utf-8")
    assert "Student Name" in body
    assert "Priya Sharma" in body
    assert "ML Essay" in body


def test_csv_export_works_with_zero_data(client):
    register(client, "Teacher16", "t16@test.com", "password123")
    login(client, "t16@test.com", "password123")

    response = client.get("/export/csv")
    assert response.status_code == 200
    assert "Student Name" in response.data.decode("utf-8")


# ============================================================
# ERROR HANDLING
# ============================================================

def test_unknown_route_returns_404(client):
    response = client.get("/this-route-does-not-exist")
    assert response.status_code == 404


def test_error_pages_dont_leak_tracebacks(client):
    response = client.get("/this-route-does-not-exist")
    assert b"Werkzeug Debugger" not in response.data
