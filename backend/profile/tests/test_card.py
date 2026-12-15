import itertools
import json
import random
from pathlib import Path

from backend.profile import (
    CARD_MAX_LEN, QUESTIONS, build_card_text, card_for_llm, normalize_answers, strip_company_name,
)
from backend.profile.card import _assemble, _header, _sentence
from backend.profile.examples import EXAMPLES
from backend.profile.validation import INDUSTRY_MAX_LEN, NAME_MAX_LEN

GOLDEN = json.loads((Path(__file__).with_name("golden_cards.json")).read_text(encoding="utf-8"))


def card_of(ex, **kw):
    a = normalize_answers(ex["answers"], require_complete=True)
    return build_card_text(a, ex["name"], ex["industry"], ex["currency"], **kw)


def test_sladkiy_den_literal():
    assert card_of(EXAMPLES["sladkiy_den"]) == (
        "Компания «Сладкий день» (кондитерская, тенге). Клиенты: частные лица. "
        "Выбирают за качество и уникальность. Продаёт через свою точку и соцсети. "
        "Покупки повторные. Зарабатывает на продаже товаров. Основное занятие: производство. "
        "Критично для работы: персонал и оборотные деньги. "
        "Зависит от нескольких ключевых поставщиков. "
        "Самые большие расходы: закупка товара или сырья, зарплата и аренда."
    )


def test_three_examples_match_golden_and_limit():
    assert len(EXAMPLES) == 3
    for key, ex in EXAMPLES.items():
        text = card_of(ex)
        assert text == GOLDEN[key]["card"]
        assert len(text) <= CARD_MAX_LEN
        assert ex["name"] in text
        a = normalize_answers(ex["answers"])
        assert card_for_llm(a, ex["industry"], ex["currency"]) == GOLDEN[key]["llm"]
        assert ex["name"] not in GOLDEN[key]["llm"]


def test_unsure_is_omitted_not_invented():
    text = card_of(EXAMPLES["kontur"])
    assert "поставщик" not in text            # q08 = None
    a = normalize_answers({"q01_customer_type": None})
    assert build_card_text(a, "Х", "магазин", "USD") == "Компания «Х» (магазин, доллары)."


def test_partial_answers_give_draft_card():
    a = normalize_answers({"q01_customer_type": "b2b", "q07_core_activity": "services"})
    assert build_card_text(a, "Х", "студия", "EUR") == (
        "Компания «Х» (студия, евро). Клиенты: компании. Основное занятие: оказание услуг.")


def test_deterministic_and_order_insensitive():
    ex = EXAMPLES["stroysnab"]
    shuffled = dict(ex["answers"])
    shuffled["q09_top_costs"] = list(reversed(shuffled["q09_top_costs"]))
    shuffled["q03_channels"] = list(reversed(shuffled["q03_channels"]))
    assert card_of({**ex, "answers": shuffled}) == card_of(ex)
    assert card_of(ex) == card_of(ex)


def test_worst_case_length_fits_exactly():
    """Предложения независимы, поэтому максимум суммы = сумма максимумов."""
    total = len(_header("x" * NAME_MAX_LEN, "y" * INDUSTRY_MAX_LEN, "USD")) + len(QUESTIONS)
    for q in QUESTIONS:
        if q.kind == "single":
            options = [c for c in q.codes]
        else:
            options = [list(c) for n in range(1, q.max_select + 1)
                       for c in itertools.combinations(q.codes, n)]
        total += max(len(_sentence(q.key, o)) for o in options)
    assert total <= CARD_MAX_LEN, total


def test_random_cards_never_exceed_limit():
    rnd = random.Random(7)
    for _ in range(3000):
        a = {}
        for q in QUESTIONS:
            r = rnd.random()
            if r < 0.1:
                continue
            if r < 0.2:
                a[q.key] = None
            elif q.kind == "single":
                a[q.key] = rnd.choice(q.codes)
            else:
                a[q.key] = rnd.sample(q.codes, rnd.randint(1, q.max_select))
        a = normalize_answers(a)
        text = build_card_text(a, "н" * NAME_MAX_LEN, "о" * INDUSTRY_MAX_LEN, rnd.choice(["KZT", "RUB", "USD", "EUR"]))
        assert len(text) <= CARD_MAX_LEN


def test_overlong_input_degrades_by_dropping_tail_not_header():
    a = normalize_answers(EXAMPLES["stroysnab"]["answers"])
    text = _assemble("Ш" * 700 + ".", a)
    assert text.startswith("Ш" * 700) and len(text) <= CARD_MAX_LEN


def test_strip_company_name():
    t = "Компания «Сладкий день» делает торты. Сладкий день растёт."
    out = strip_company_name(t, "Сладкий день")
    assert "Сладкий" not in out and "сладкий" not in out
    assert out == "Компания делает торты. Компания растёт."
