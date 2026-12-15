from datetime import datetime, timedelta, timezone

import pytest

from backend.profile import (
    ProfileExistsError, ProfileHistory, ProfileNotFoundError, ProfileValidationError, build_card_text,
)
from backend.profile.examples import EXAMPLES

CONTRACT_KEYS = {"company_id", "name", "industry", "currency", "answers", "card_text", "card_source",
                 "version", "updated_at", "is_complete"}
C1 = "11111111-1111-4111-8111-111111111111"
C2 = "22222222-2222-4222-8222-222222222222"


class Clock:
    def __init__(self):
        self.t = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        self.t += timedelta(minutes=1)
        return self.t


def make():
    h = ProfileHistory(clock=Clock())
    ex = EXAMPLES["sladkiy_den"]
    rec = h.create(C1, ex["name"], ex["industry"], ex["currency"], ex["answers"])
    return h, rec


def test_create_gives_v1_and_contract_shape():
    h, rec = make()
    c = rec.to_contract()
    assert set(c) == CONTRACT_KEYS and c["version"] == 1
    assert c["card_source"] == "template" and c["is_complete"] is True
    assert c["updated_at"] == "2026-11-11T12:01:00+00:00"
    assert len(c["card_text"]) <= 800 and "Сладкий день" in c["card_text"]
    c["answers"]["q01_customer_type"] = "zzz"   # копия, оригинал не страдает
    assert rec.answers["q01_customer_type"] == "b2c"


def test_duplicate_and_missing():
    h, _ = make()
    with pytest.raises(ProfileExistsError):
        h.create(C1, "X", "y", "KZT")
    with pytest.raises(ProfileNotFoundError):
        h.latest("nope")
    with pytest.raises(ProfileNotFoundError):
        h.get(C1, 5)


def test_update_bumps_version_only_on_change():
    h, v1 = make()
    same = h.update(C1, answers_patch={"q01_customer_type": "b2c"})
    assert same.version == 1
    v2 = h.update(C1, answers_patch={"q01_customer_type": "both", "q08_supplier_dependency": None})
    assert v2.version == 2 and "частные лица и компании" in v2.card_text
    assert "поставщик" not in v2.card_text
    assert h.get(C1, 1).answers["q01_customer_type"] == "b2c"      # история цела
    assert [v for v, _ in h.versions(C1)] == [1, 2]


def test_update_rejects_invalid_and_keeps_state():
    h, _ = make()
    with pytest.raises(ProfileValidationError):
        h.update(C1, answers_patch={"q02_value_drivers": ["price", "quality", "speed", "service"]})
    with pytest.raises(ProfileValidationError):
        h.update(C1, currency="GBP")
    assert h.latest(C1).version == 1


def test_company_field_change_rebuilds_card():
    h, _ = make()
    v2 = h.update(C1, currency="RUB", industry="пекарня")
    assert v2.version == 2 and "(пекарня, рубли)" in v2.card_text


def test_manual_card_survives_answer_changes_and_marks_stale():
    h, _ = make()
    v2 = h.set_card_text(C1, "Мы печём торты на заказ.")
    assert (v2.card_source, v2.card_stale, v2.version) == ("manual", False, 2)
    assert v2.to_contract()["card_source"] == "user"
    v3 = h.update(C1, answers_patch={"q04_relationship": "one_time"})
    assert v3.card_text == "Мы печём торты на заказ." and v3.card_stale is True and v3.version == 3
    v4 = h.regenerate_card(C1)
    assert v4.card_source == "auto" and not v4.card_stale and "разовые" in v4.card_text
    assert v4.to_contract()["card_source"] == "template"


def test_manual_card_validation_and_equal_to_template():
    h, v1 = make()
    with pytest.raises(ProfileValidationError):
        h.set_card_text(C1, "   ")
    with pytest.raises(ProfileValidationError):
        h.set_card_text(C1, "я" * 801)
    assert h.set_card_text(C1, v1.card_text).version == 1       # совпало с шаблоном — без изменений
    h.set_card_text(C1, "Свой текст")
    assert h.set_card_text(C1, "Свой текст").version == 2       # повтор не создаёт версию


def test_diff():
    h, _ = make()
    h.update(C1, answers_patch={"q01_customer_type": "both", "q08_supplier_dependency": None})
    d = h.diff(C1, 1, 2)
    assert d["answers"]["q01_customer_type"] == {"old": "b2c", "new": "both"}
    assert d["answers"]["q08_supplier_dependency"] == {"old": "several", "new": None}
    assert "card_text" in d["fields"]
    h2 = ProfileHistory(clock=Clock())
    h2.create(C2, "Х", "магазин", "USD")
    full = dict(EXAMPLES["stroysnab"]["answers"])
    h2.update(C2, answers_patch=full)                      # незавершённая v1 правится на месте
    h2.update(C2, answers_patch={"q01_customer_type": "both"})
    assert h2.diff(C2, 1, 2)["answers"] == {"q01_customer_type": {"old": "b2b", "new": "both"}}


def test_llm_request_has_no_company_name_or_free_text_facts():
    h, rec = make()
    req = rec.llm_card_request()
    assert req["task"] == "card" and req["language"] == "ru"
    assert set(req["facts"]) == {"currency", "answers"}
    assert "Сладкий день" not in str(req)
    # то же для карточки, исправленной вручную
    rec2 = h.set_card_text(C1, "Компания «Сладкий день» печёт торты.")
    assert "Сладкий день" not in str(rec2.llm_card_request())


def test_card_matches_builder():
    h, rec = make()
    assert rec.card_text == build_card_text(rec.answers, rec.name, rec.industry, rec.currency)


# ---------- R13: незавершённая версия правится на месте, завершённая неизменяема ----------

def test_incomplete_version_is_edited_in_place():
    clock = Clock()
    h = ProfileHistory(clock=clock)
    v1 = h.create(C2, "Х", "магазин", "USD", {"q01_customer_type": "b2b"})
    assert not v1.is_complete and v1.to_contract()["is_complete"] is False
    keys = list(EXAMPLES["stroysnab"]["answers"])
    for i, key in enumerate(keys[1:-1], start=2):
        rec = h.update(C2, answers_patch={key: EXAMPLES["stroysnab"]["answers"][key]})
        assert rec.version == 1 and not rec.is_complete and len(rec.answers) == i
    assert [v for v, _ in h.versions(C2)] == [1]
    assert h.latest(C2).updated_at > v1.updated_at              # updated_at сдвигается
    # ручная правка карточки на незавершённой версии — тоже на месте
    rec = h.set_card_text(C2, "Свой текст")
    assert rec.version == 1 and rec.to_contract()["card_source"] == "user"
    rec = h.regenerate_card(C2)
    assert rec.version == 1 and rec.to_contract()["card_source"] == "template"
    # последний ответ завершает ту же версию 1
    done = h.update(C2, answers_patch={keys[-1]: None})          # «Затрудняюсь» тоже ответ
    assert done.version == 1 and done.is_complete
    assert [v for v, _ in h.versions(C2)] == [1]


def test_complete_version_is_immutable():
    h, v1 = make()
    snapshot = v1.to_contract()
    v2 = h.update(C1, answers_patch={"q04_relationship": "one_time"})
    v3 = h.set_card_text(C1, "Свой текст")
    v4 = h.update(C1, name="Сладкий день плюс")
    v5 = h.regenerate_card(C1)
    assert [r.version for r in (v2, v3, v4, v5)] == [2, 3, 4, 5]
    assert all(r.is_complete for r in (v2, v3, v4, v5))
    assert h.get(C1, 1).to_contract() == snapshot                # версия 1 не изменилась
    assert h.get(C1, 2).card_source == "auto" and h.get(C1, 3).card_source == "manual"


def test_complete_profile_cannot_become_incomplete():
    h, _ = make()
    rec = h.update(C1, answers_patch={k: None for k in EXAMPLES["sladkiy_den"]["answers"]})
    assert rec.is_complete and rec.version == 2                  # null — ответ, ключи на месте


def test_is_complete_means_all_nine_keys():
    h = ProfileHistory(clock=Clock())
    rec = h.create(C2, "Х", "магазин", "USD", {k: None for k in EXAMPLES["kontur"]["answers"]})
    assert rec.is_complete and rec.to_contract()["is_complete"] is True
    rec2 = ProfileHistory(clock=Clock()).create(C2, "Х", "магазин", "USD")
    assert not rec2.is_complete and rec2.answers == {}
