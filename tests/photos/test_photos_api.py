"""POST /photos/read, and starting a session from a photo's text."""

import base64
import json

import pytest
from sqlalchemy import select

from app.sessions.models import QuestionSession
from app.usage.models import LLMCall
from tests.fakes import ScriptedProvider
from tests.reports.conftest import PASSWORD, bearer
from tests.sessions.conftest import sign_in_new_student, signed_out_client
from tutor_core.providers import Completion, Usage

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 100
GIF = b"GIF89a" + b"\x00" * 100
QUESTION = "Simplify $\\frac{3}{4} + \\sqrt{25}$"


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


class VisionProvider(ScriptedProvider):
    """ScriptedProvider that can also read photos, giving `reading` (or raising)."""

    model = "gpt-6.1-terra"

    def __init__(self, error: Exception | None = None, raw: str | None = None, **reading):
        super().__init__()
        self.error = error
        self.raw = raw
        self.reading = {
            "contains": "question",
            "question": QUESTION,
            "has_diagram": False,
            "personal_message": False,
            "shows_person": False,
            "inappropriate": False,
            **reading,
        }
        self.images = []

    def complete_with_image(self, system, user, image):
        self.images.append((user, image))
        if self.error:
            raise self.error
        return Completion(self.raw or json.dumps(self.reading), Usage(1500, 80))


def student_client(db_factory, provider=None, **settings):
    client = signed_out_client(db_factory, provider or VisionProvider(), **settings)
    client.headers.update(sign_in_new_student(client))
    return client


def _calls(db_factory) -> list[LLMCall]:
    with db_factory() as db:
        return list(db.scalars(select(LLMCall).order_by(LLMCall.id)))


def test_a_photo_is_read_into_text_and_its_usage_saved(db_factory):
    provider = VisionProvider(has_diagram=True)
    client = student_client(db_factory, provider)
    r = client.post("/photos/read", json={"image": b64(JPEG), "note": "part b only"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok"
    assert body["text"] == QUESTION
    assert body["has_diagram"] is True
    assert body["message"].startswith("Here's what I read")
    [(user, image)] = provider.images
    assert image.media_type == "image/jpeg" and image.data == JPEG
    assert "part b only" in user
    [call] = _calls(db_factory)
    assert body["photo_read_id"] == call.id
    assert (call.purpose, call.input_tokens, call.session_id) == ("read_photo", 1500, None)


@pytest.mark.parametrize(
    "image, media_type",
    [
        (b64(PNG), "image/png"),
        (b64(WEBP), "image/webp"),
        ("data:image/jpeg;base64," + b64(JPEG), "image/jpeg"),
        # the type comes from the bytes, not from what the client claims
        ("data:image/png;base64," + b64(JPEG), "image/jpeg"),
    ],
)
def test_image_types(db_factory, image, media_type):
    provider = VisionProvider()
    client = student_client(db_factory, provider)
    assert client.post("/photos/read", json={"image": image}).status_code == 200
    assert provider.images[0][1].media_type == media_type


@pytest.mark.parametrize(
    "image, detail",
    [
        (b64(GIF), "JPEG, PNG or WebP"),
        ("not base64!!", "couldn't be opened"),
        (b64(JPEG + b"\x00" * 2000), "too big"),
    ],
)
def test_bad_images_are_refused_before_any_model_call(db_factory, image, detail):
    provider = VisionProvider()
    client = student_client(db_factory, provider, max_photo_bytes=1000)
    r = client.post("/photos/read", json={"image": image})
    assert r.status_code == 422
    assert detail in r.json()["detail"]
    assert provider.images == []
    assert _calls(db_factory) == []


@pytest.mark.parametrize(
    "reading, status",
    [
        ({"inappropriate": True}, "refused"),
        ({"shows_person": True}, "refused"),
        ({"contains": "no_question", "question": ""}, "no_question"),
        ({"contains": "unreadable", "question": ""}, "unreadable"),
    ],
)
def test_unusable_photos_say_what_to_do_and_give_no_text(db_factory, reading, status):
    client = student_client(db_factory, VisionProvider(**reading))
    body = client.post("/photos/read", json={"image": b64(JPEG)}).json()
    assert body["status"] == status
    assert body["text"] == "" and body["photo_read_id"] is None
    assert body["message"]
    assert len(_calls(db_factory)) == 1  # the call was still paid for


def test_a_failed_read_is_a_502_but_its_usage_is_kept(db_factory):
    client = student_client(db_factory, VisionProvider(raw="no json here"))
    r = client.post("/photos/read", json={"image": b64(JPEG)})
    assert r.status_code == 502
    assert "type the question" in r.json()["detail"]
    assert len(_calls(db_factory)) == 1


@pytest.mark.parametrize(
    "provider", [VisionProvider(error=RuntimeError("down")), ScriptedProvider()]
)
def test_provider_errors_and_models_without_vision_are_a_502(db_factory, provider):
    client = student_client(db_factory, provider)
    r = client.post("/photos/read", json={"image": b64(JPEG)})
    assert r.status_code == 502
    assert "down" not in r.json()["detail"]


def test_daily_photo_limit(db_factory):
    client = student_client(db_factory, daily_photo_limit=2)
    for _ in range(2):
        assert client.post("/photos/read", json={"image": b64(JPEG)}).status_code == 200
    r = client.post("/photos/read", json={"image": b64(JPEG)})
    assert r.status_code == 429
    assert "type your question" in r.json()["detail"]
    # another student has their own count
    other = student_client(db_factory, daily_photo_limit=2)
    assert other.post("/photos/read", json={"image": b64(JPEG)}).status_code == 200


def test_only_students_can_send_photos(db_factory):
    client = signed_out_client(db_factory, VisionProvider())
    assert client.post("/photos/read", json={"image": b64(JPEG)}).status_code == 401
    parent = bearer(
        client.post(
            "/parents/register",
            json={"display_name": "Nadia", "email": "nadia@example.com", "password": PASSWORD},
        )
    )
    r = client.post("/photos/read", json={"image": b64(JPEG)}, headers=parent)
    assert r.status_code == 403


def test_a_session_started_from_a_photo_is_marked_and_owns_the_read(db_factory):
    client = student_client(db_factory)
    read = client.post("/photos/read", json={"image": b64(JPEG)}).json()
    edited = read["text"] + "\n\nI'm stuck on the root part"
    r = client.post("/sessions", json={"question": edited, "photo_read_id": read["photo_read_id"]})
    assert r.status_code == 201, r.text
    session = r.json()
    assert session["from_photo"] is True
    assert session["question"] == edited  # the student's checked text is the question
    assert client.get("/sessions").json()[0]["from_photo"] is True
    read_call = next(c for c in _calls(db_factory) if c.purpose == "read_photo")
    assert str(read_call.session_id) == session["id"]

    # one photo reading starts one session
    again = client.post("/sessions", json={"question": "x", "photo_read_id": read_call.id})
    assert again.status_code == 409


def test_a_chapter_page_starts_a_learn_chat(db_factory):
    provider = VisionProvider(contains="topic", question="", topic="Fractions")
    provider.route_mode = "learn"  # what the route call makes of "Can you teach me about ...?"
    client = student_client(db_factory, provider)
    read = client.post("/photos/read", json={"image": b64(JPEG)}).json()
    assert (read["status"], read["kind"]) == ("ok", "topic")
    assert read["text"] == "Can you teach me about Fractions?" and "teach it" in read["message"]

    r = client.post(
        "/sessions", json={"question": read["text"], "photo_read_id": read["photo_read_id"]}
    )
    assert r.status_code == 201, r.text
    assert (r.json()["mode"], r.json()["from_photo"]) == ("learn", True)
    assert provider.routes == ["Student's message:\nCan you teach me about Fractions?"]


def test_typed_questions_are_not_marked(db_factory):
    client = student_client(db_factory)
    r = client.post("/sessions", json={"question": "Solve 3x + 5 = 20"})
    assert r.json()["from_photo"] is False
    with db_factory() as db:
        assert db.scalar(select(QuestionSession.from_photo)) is False


def test_another_students_photo_reading_cant_be_used(db_factory):
    owner = student_client(db_factory)
    read_id = owner.post("/photos/read", json={"image": b64(JPEG)}).json()["photo_read_id"]
    other = student_client(db_factory)
    r = other.post("/sessions", json={"question": "x", "photo_read_id": read_id})
    assert r.status_code == 409
    assert _calls(db_factory)[0].session_id is None
