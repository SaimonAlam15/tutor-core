import json

from tutor_core.guard import AnswerKey, find_leak, make_answer_key

Q = "Find the highest common factor (HCF) of 84 and 126."
KEY = AnswerKey("42", "number", "verified")


class KeyProvider:
    def __init__(self, out):
        self.out = out

    def complete(self, system, user):
        return self.out if isinstance(self.out, str) else json.dumps(self.out)


def test_key_is_kept_only_when_sympy_agrees():
    good = make_answer_key(
        KeyProvider({"final_answer": "42", "kind": "number", "compute": "gcd(84, 126)"}), Q
    )
    assert (good.answer, good.status) == ("42", "verified")
    wrong = make_answer_key(
        KeyProvider({"final_answer": "21", "kind": "number", "compute": "gcd(84, 126)"}), Q
    )
    assert (wrong.answer, wrong.status) == (None, "unverified")
    assert make_answer_key(KeyProvider("not json"), Q).status == "unverified"
    assert (
        make_answer_key(KeyProvider({"final_answer": "42", "kind": "number"}), Q).status
        == "unverified"
    )


def test_find_leak():
    assert find_leak("84 = 2 x 42, so...", KEY, Q)
    assert find_leak("Can you list the factors of 84?", KEY, Q) is None
    assert find_leak("84 = 2 x 42", AnswerKey(None, None, "unverified"), Q) is None


def test_other_measurement_units_are_not_leaks():
    q = "A bus travels 150 km in 2 hours 30 minutes. Find its average speed in km/h."
    key = AnswerKey("60 km/h", "number", "verified")
    assert find_leak("There are $60$ minutes in an hour.", key, q) is None
    assert find_leak("So its speed is 60 km/h.", key, q)
    sweets = AnswerKey("48", "number", "verified")
    assert find_leak(
        "Nila gets 48 sweets.",
        sweets,
        "Rafi and Nila share 84 sweets in the ratio 3 : 4. How many does Nila get?",
    )


def test_answer_numbers_that_are_in_the_question_leak_only_as_results():
    q = "Solve 5x - 7 = 18"
    key = AnswerKey("x = 5", "solutions", "verified")
    assert find_leak("Add 7 to both sides: 5x = 25, so x = 5.", key, q)
    assert find_leak("Start by adding 7 to both sides of 5x - 7 = 18.", key, q) is None
    mean = AnswerKey("14", "number", "verified")
    mq = "Find the mean of 12, 15, 9, 20 and 14."
    assert find_leak("Add them up and divide by 5: the mean is 14.", mean, mq)
    assert (
        find_leak("Add 12, 15, 9, 20 and 14, then divide by how many there are.", mean, mq) is None
    )


def test_same_answer_in_another_form_is_a_leak():
    q = "Work out 2/3 + 3/4. Give your answer as a mixed number."
    key = AnswerKey("1 5/12", "number", "verified")
    assert find_leak("Adding gives 17/12.", key, q)
    assert find_leak("That's 1 5/12.", AnswerKey("17/12", "number", "verified"), q)
    assert find_leak("Find a common denominator first.", key, q) is None
    assert find_leak(
        "The angle is 135 degrees.",
        AnswerKey("135°", "number", "verified"),
        "Find the size of one interior angle of a regular octagon.",
    )
    assert find_leak(
        "It grows to Tk 59550.80.",
        AnswerKey("Tk 59,550.80", "number", "verified"),
        "Tk 50000 is invested at 6% per year compound interest.",
    )
    assert find_leak(
        "So you get x² + 2x - 15.",
        AnswerKey("x^2 + 2x - 15", "expr", "verified"),
        "Expand and simplify (x + 5)(x - 3)",
    )
