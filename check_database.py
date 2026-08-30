"""
check_database.py -- DEVELOPMENT DIAGNOSTIC

Prints a quick summary of what's in the local database: how many
accounts, uploaded works, and flagged analyses exist. Useful for
sanity checking after running seed scripts or debugging locally.
Read-only -- safe to run anytime, including against real data.
"""

from app import app
from models import User, StudentWork, WorkAnalysis, SourceMatch, ReviewCase

with app.app_context():

    users = User.query.all()
    teachers = [u for u in users if u.role == "teacher"]
    students = [u for u in users if u.role == "student"]
    works = StudentWork.query.all()
    analyses = WorkAnalysis.query.all()
    matches = SourceMatch.query.all()
    cases = ReviewCase.query.all()

    flagged = [
        a for a in analyses
        if a.overall_risk != "LOW"
    ]

    print()
    print("================================")
    print("       DATABASE SUMMARY")
    print("================================")
    print(f"Accounts:           {len(users)}  ({len(teachers)} teacher, {len(students)} student)")
    print(f"Uploaded works:      {len(works)}")
    print(f"Analyses run:        {len(analyses)}")
    print(f"Flagged for review:  {len(flagged)}")
    print(f"Source matches:      {len(matches)}")
    print(f"Review cases:        {len(cases)}")
    print()

    if works:
        print("--- Uploaded work ---")
        for w in works:
            analysis = WorkAnalysis.query.filter_by(work_id=w.id).first()
            risk = analysis.overall_risk if analysis else "NOT ANALYZED"
            case = ReviewCase.query.filter_by(work_id=w.id).first()
            case_info = f", case={case.status}" if case else ""
            print(f"  #{w.id} '{w.title}' ({w.student_name}) -- {risk}{case_info}")
        print()
