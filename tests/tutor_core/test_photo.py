"""Reading a photo of a question into text (tutor_core/photo.py)."""

import json

import pytest

from tutor_core.photo import read_photo, to_reading
from tutor_core.providers import Completion, Image, Provider
from tutor_core.usage import MeteredProvider, UsageMeter

PNG = Image(b"\x89PNG\r\n\x1a\nfake", "image/png")


def model_out(**overrides) -> dict:
    return {
        "contains": "question",
        "question": "Simplify $\\frac{3}{4} + \\sqrt{25}$",
        "has_diagram": False,
        "personal_message": False,
        "shows_person": False,
        "inappropriate": False,
        **overrides,
    }


class VisionProvider(Provider):
    def __init__(self, raw: str):
        self.raw = raw
        self.calls: list[tuple[str, str, Image]] = []

    def complete_with_image(self, system, user, image):
        self.calls.append((system, user, image))
        return Completion(self.raw)


def test_a_readable_question_comes_back_as_text():
    r = to_reading(model_out())
    assert (r.status, r.text) == ("ok", "Simplify $\\frac{3}{4} + \\sqrt{25}$")


@pytest.mark.parametrize(
    "overrides, status",
    [
        ({"inappropriate": True}, "refused"),
        ({"shows_person": True}, "refused"),
        # refusals win even when there's a question in the picture too
        ({"shows_person": True, "contains": "question"}, "refused"),
        ({"contains": "no_question", "question": ""}, "no_question"),
        ({"contains": "question", "question": "  "}, "no_question"),
        ({"contains": "something else"}, "no_question"),
        ({"contains": "unreadable", "question": "[unclear]"}, "unreadable"),
    ],
)
def test_unusable_photos(overrides, status):
    r = to_reading(model_out(**overrides))
    assert r.status == status
    assert r.text == ""


def test_a_page_that_explains_a_topic_asks_to_learn_it():
    r = to_reading(
        model_out(contains="topic", question="", topic="Fractions: equivalent fractions.")
    )
    assert (r.status, r.kind) == ("ok", "topic")
    assert r.text == "Can you teach me about Fractions: equivalent fractions?"
    # without a topic line there's nothing to learn from it
    assert to_reading(model_out(contains="topic", question="", topic=" ")).status == "no_question"
    # the student's own words still reach the tutor, before the ask
    r = to_reading(
        model_out(contains="topic", question="im scared", topic="Ratio", personal_message=True)
    )
    assert (r.text, r.personal_message) == ("im scared\nCan you teach me about Ratio?", True)


def test_the_students_own_words_are_kept_even_without_a_question():
    # rule 7 can only see what reaches the tutor as text, so a note isn't dropped
    words = "i dont want to go home tonight"
    for contains in ("no_question", "unreadable"):
        r = to_reading(model_out(contains=contains, question=words, personal_message=True))
        assert (r.status, r.text, r.personal_message) == ("ok", words, True)


def test_read_photo_sends_the_picture_and_the_note():
    provider = VisionProvider(json.dumps(model_out(has_diagram=True)))
    r = read_photo(provider, PNG, note="  only part b ")
    system, user, image = provider.calls[0]
    assert image is PNG
    assert "Requested step: **read_photo**" in system
    assert user.endswith("The student's note about it: only part b")
    assert r.status == "ok" and r.has_diagram


def test_a_reply_that_isnt_json_is_a_failed_read():
    assert read_photo(VisionProvider("sorry, I can't"), PNG).status == "failed"
    assert read_photo(VisionProvider('["a list"]'), PNG).status == "failed"


def test_providers_without_vision_say_so():
    with pytest.raises(NotImplementedError):
        Provider().complete_with_image("s", "u", PNG)


def test_photo_reads_are_metered_as_read_photo():
    meter = UsageMeter()
    provider = MeteredProvider(VisionProvider(json.dumps(model_out())), meter)
    read_photo(provider, PNG)
    [call] = meter.drain()
    assert call.purpose == "read_photo"
    assert call.usage.estimated  # the fake reports no usage
