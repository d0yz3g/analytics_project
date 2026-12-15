import pytest

from backend.profile import ProfileValidationError, Questionnaire


def test_start_state():
    q = Questionnaire.new()
    p = q.progress()
    assert (p.total, p.answered, p.percent, p.current, p.can_finish) == (9, 0, 0, 1, False)
    assert q.current_question().number == 1


def test_progress_through_all_nine():
    q = Questionnaire.new()
    q.answer("q01_customer_type", "b2c")
    assert q.progress().percent == 11 and q.current == 2
    q.answer(2, ["price"])
    q.answer_unsure(3)
    q.answer(4, "repeat")
    q.answer(5, ["sale"])
    q.answer(6, ["staff"])
    q.answer(7, "trade")
    q.answer(8, "none")
    p = q.answer(9, None)
    assert p.answered == 9 and p.unsure == 2 and p.percent == 100
    assert p.can_finish and p.current is None and q.current_question() is None
    assert q.result()["q03_channels"] is None


def test_invalid_answer_not_stored():
    q = Questionnaire.new()
    with pytest.raises(ProfileValidationError):
        q.answer(2, ["price", "quality", "speed", "service"])
    assert q.progress().answered == 0 and q.current == 1


def test_skip_returns_later():
    q = Questionnaire.new()
    q.skip()                      # пропустили 1
    assert q.current == 2 and q.progress().skipped == 1
    for n, v in [(2, ["price"]), (3, ["site"]), (4, "repeat"), (5, ["sale"]),
                 (6, ["staff"]), (7, "trade"), (8, "none")]:
        q.answer(n, v)
    assert q.current == 9
    q.answer(9, ["payroll"])
    assert q.current == 1          # вернулись к пропущенному
    assert not q.progress().can_finish
    with pytest.raises(ProfileValidationError):
        q.result()
    q.answer(1, "b2b")
    assert q.progress().skipped == 0 and q.is_complete


def test_skip_answered_rejected():
    q = Questionnaire.new()
    q.answer(1, "b2c")
    with pytest.raises(ValueError):
        q.skip(1)


def test_back_and_change_answer():
    q = Questionnaire.new()
    q.answer(1, "b2c")
    q.answer(2, ["price"])
    assert q.current == 3
    q.back()
    assert q.current == 2
    q.answer(2, ["quality"])       # изменили ответ
    assert q.answers["q02_value_drivers"] == ["quality"]
    assert q.current == 3
    assert q.back().current == 2 and q.back().current == 1 and q.back().current == 1


def test_resume_roundtrip():
    q = Questionnaire.new()
    q.answer(1, "both")
    q.skip()
    q.answer(3, ["social", "offline"])
    state = q.to_dict()
    r = Questionnaire.from_dict(state)
    assert r.to_dict() == state
    assert r.answers["q03_channels"] == ["offline", "social"]
    assert r.progress().skipped == 1 and r.current == q.current


def test_resume_from_saved_answers_goes_to_first_pending():
    q = Questionnaire.from_answers({"q01_customer_type": "b2c", "q02_value_drivers": None})
    assert q.current == 3 and q.progress().answered == 2


def test_bad_state_rejected():
    with pytest.raises(ProfileValidationError):
        Questionnaire.from_dict({"version": 99})
    with pytest.raises(ProfileValidationError):
        Questionnaire.from_dict({"version": 1, "answers": {"q01_customer_type": "zzz"}})
