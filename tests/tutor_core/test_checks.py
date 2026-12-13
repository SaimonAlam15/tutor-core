from tutor_core.answer_check import check
from tutor_core.leak import answer_leak

RECTANGLE = {
    "question": "A rectangle is 12 cm long and 7.5 cm wide. Find its area.",
    "answer": "90 cm^2",
    "kind": "number",
}


def test_trailing_words_are_units():
    assert check("48 sweets", "48", "number").ok
    assert check("Tk 59,550.80", "Tk 59550.80", "number", 0.01).ok
    assert check("5 pi", "5*pi", "number").ok
    assert not check("49 sweets", "48", "number").ok


def test_unit_exponent_is_not_an_answer_value():
    assert answer_leak("Try splitting 12 into 10 + 2.", RECTANGLE) is None
    assert answer_leak("So the area is 90.", RECTANGLE)


def test_positive_answer_is_not_matched_inside_a_negative_number():
    item = {"question": "Solve x^2 + x - 12 = 0", "answer": "x = 3 or x = -4", "kind": "solutions"}
    assert answer_leak("Check your guess: (-3)^2 + (-3) - 12 = -6.", item) is None
    assert answer_leak("So x = 3 works.", item)
    assert answer_leak("Try x = -4.", item)
