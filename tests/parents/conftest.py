"""Parents fixtures: reuse the students client, plus ready-made request bodies."""

import pytest

from tests.students.conftest import client  # noqa: F401  (same app and test settings)


@pytest.fixture
def parent_registration() -> dict:
    return {
        "display_name": "Nadia",
        "email": "nadia@example.com",
        "password": "correct-horse-battery",
    }


@pytest.fixture
def child() -> dict:
    return {
        "display_name": "Rafi",
        "grade": 7,
        "date_of_birth": "2013-01-01",
        "board": "edexcel",
        "username": "rafi_7",
        "password": "child-password-123",
        "consent": True,
    }
