"""HTTP API for the tutor. Run with: uvicorn app.main:app --reload

core/       shared infrastructure only (config, model providers)
tutoring/   the tutoring module: router (HTTP), schemas, service (logic)
New domains (sessions, students, subjects) get their own module in the same shape.
"""
