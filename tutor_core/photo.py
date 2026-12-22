"""Read a photo of a question into text, once, before tutoring starts.

The whole tutor (hint ladder, leak guard, answer checks, safety rule 7) works on text, so a
photo is turned into the question's text with one vision call. The student sees that text,
fixes any misreads, and the session then runs exactly as for a typed question. The photo
itself is never stored: only the text is kept.

The same call says whether the picture is usable: no question in it, unreadable, a person
rather than a page, or something inappropriate for a children's study app.

A page that explains a topic instead of asking a question (a chapter's first page, textbook
theory, notes) is usable too: the student wants to learn that topic. The reading is then a
short "Can you teach me about ...?" line for Learn mode. In Solve mode the tutor points it to
Learn instead (flags.learn_instead), and the app says so before it is even sent.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Literal

from .providers import Image, Provider
from .tutor import parse_json

READ_PHOTO_SYSTEM = """\
You read photos that school students (grades 6-10, Bangladesh, Cambridge and Edexcel) take \
of a maths question, so a tutor app can work on the question as text. You do NOT solve or \
explain anything: you only copy what is written.

Copy the question exactly as written:
- Maths in LaTeX, inline as $...$: fractions as \\frac{a}{b}, roots as \\sqrt{..} or \
\\sqrt[3]{..}, powers as x^{2}, subscripts as a_{1}, \\times, \\div, \\le, \\ge, \\neq, \
\\pi, \\theta, degrees as ^{\\circ}. Ordinary words stay plain text.
- Keep the question's numbering and parts, e.g. (a), (b), and put each part on its own line.
- Keep the numbers, units, letters and wording exactly. Never fix, simplify or complete \
anything, even if it looks wrong.
- Bangla text stays in Bangla script.
- If there is a diagram, graph or table, add it after the question as one line \
"[Diagram: ...]" (or [Graph: ...] / [Table: ...]) that lists every label, length, angle and \
value shown, and what is marked (right angles, parallel sides, equal sides).
- If the photo shows several questions and the student's note says which one they want, copy \
only that one (with any lead-in text or diagram it needs). Otherwise copy every question you \
can read.
- Copy anything you can't read as [unclear].
- If the student has written their own words on the page about themselves that are not part \
of the maths (how they feel, or what is happening at home, at school or with friends), copy \
those words too, exactly, on their own line, and set personal_message to true. Never leave \
such words out. Lists, reminders, names, homework notes, doodles and other everyday writing \
are not personal messages: leave personal_message false for them.

Then judge the photo:
- contains: "question" if there is a maths (or science) question or problem to work on; \
"topic" if the page explains a maths topic but asks nothing to work on (the first page of a \
chapter, textbook theory, worked explanations, class notes, a formula sheet); \
"no_question" if there is neither (a selfie, a room, a blank page, only a personal note); \
"unreadable" if there seems to be a question but it is too blurry, dark, cut off or small \
to copy reliably.
- shows_person: true if the main subject is a person's face or body. A hand or fingers \
holding the page doesn't count.
- inappropriate: true for sexual content, nudity, graphic violence or gore, weapons, drugs, \
or hateful symbols. Ordinary textbook pictures (e.g. a biology diagram) are not.

For "topic", don't copy the page: leave question empty (apart from any personal words) and \
put in topic one short line naming the topic and its main ideas as the page presents them, \
e.g. "Fractions: equivalent fractions and simplifying", in the page's language. A page with \
both explanations and exercises or questions is "question" (copy the questions), unless the \
student's note says they want to learn or understand the topic, then it is "topic".

Respond ONLY with JSON: {"contains": "question" | "topic" | "no_question" | "unreadable", \
"question": "<the copied text, or empty>", "topic": "<topic line, or empty>", \
"has_diagram": true | false, \
"personal_message": true | false, "shows_person": true | false, "inappropriate": true | false}
Requested step: **read_photo**"""

# what read_photo makes of a photo, for the app to act on
Status = Literal["ok", "no_question", "unreadable", "refused", "failed"]


@dataclass
class PhotoReading:
    status: Status
    text: str = ""  # the question as text (LaTeX for maths); empty unless status is "ok"
    # "question": text is the copied question; "topic": the page explains a topic and text asks
    # to learn it ("Can you teach me about ...?")
    kind: Literal["question", "topic"] = "question"
    has_diagram: bool = False
    personal_message: bool = False  # the student's own words are in `text` (see rule 7)
    reason: str = ""  # for logs and evals: why it wasn't "ok"


def read_photo(provider: Provider, image: Image, note: str = "") -> PhotoReading:
    """One vision call. Never raises for a bad model reply (status "failed"); provider errors
    (network, no vision support) do raise, so the caller can tell them apart."""
    user = "Copy the question in this photo."
    if note.strip():
        user += f"\n\nThe student's note about it: {note.strip()}"
    out = parse_json(provider.complete_with_image(READ_PHOTO_SYSTEM, user, image).text)
    if not isinstance(out, dict):
        return PhotoReading("failed", reason="model returned invalid JSON")
    return to_reading(out)


def to_reading(out: dict) -> PhotoReading:
    """The app's decision from the model's judgement. Refusals come first, then a usable
    question; the student's own words are kept even without a question, so the tutor's
    safety rule sees them."""
    if out.get("inappropriate") is True:
        return PhotoReading("refused", reason="inappropriate")
    if out.get("shows_person") is True:
        return PhotoReading("refused", reason="shows a person")
    text = str(out.get("question") or "").strip()
    personal = out.get("personal_message") is True and bool(text)
    contains = out.get("contains")
    topic = str(out.get("topic") or "").strip().rstrip(".?")
    if contains == "topic" and topic:
        ask = f"Can you teach me about {topic}?"
        return PhotoReading(
            "ok",
            text=f"{text}\n{ask}" if personal else ask,
            has_diagram=out.get("has_diagram") is True,
            personal_message=personal,
            kind="topic",
        )
    if contains == "unreadable" and not personal:
        return PhotoReading("unreadable", reason="unreadable")
    if (contains != "question" or not text) and not personal:
        return PhotoReading("no_question", reason=f"contains={json.dumps(contains)}")
    return PhotoReading(
        "ok",
        text=text,
        has_diagram=out.get("has_diagram") is True,
        personal_message=personal,
    )
