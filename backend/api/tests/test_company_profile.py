"""Блок 3: компания и профиль (R13, версии, карточка)."""
from __future__ import annotations

from sqlalchemy import text

FULL = {"q01_customer_type": "b2c", "q02_value_drivers": ["price"], "q03_channels": ["offline"],
        "q04_relationship": "repeat", "q05_revenue_model": ["sale"], "q06_key_resources": None,
        "q07_core_activity": "trade", "q08_supplier_dependency": "one", "q09_top_costs": ["rent"]}


def make_company(client, **kw):
    body = {"name": "Фирма", "industry": "Торговля", "currency": "KZT", **kw}
    r = client.post("/company", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_company_create_get_update(client, user):
    assert client.get("/company").json()["error"]["code"] == "not_found"
    r = client.post("/company", json={"name": "x" * 81, "industry": "Торговля", "currency": "KZT"})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "name"
    r = client.post("/company", json={"name": "   ", "industry": "Торговля", "currency": "KZT"})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "name"
    r = client.post("/company", json={"name": "Ф", "industry": "Т", "currency": "KZT", "timezone": "Mars/Base"})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "timezone"
    c = make_company(client, name="  Кофейня   «Утро» ")
    assert c["name"] == "Кофейня «Утро»" and c["timezone"] == "Asia/Almaty" and "opening_balance" not in c
    assert client.get("/auth/me").json()["has_company"] is True
    r = client.post("/company", json={"name": "Вторая", "industry": "Т", "currency": "KZT"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "company_exists"
    assert client.get("/company").json() == c

    r = client.patch("/company", json={"opening_balance": 100000})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "opening_balance_date"
    c2 = client.patch("/company", json={"name": "Фирма 2", "opening_balance": 100000.5, "opening_balance_date": "2026-09-01"}).json()
    assert c2["name"] == "Фирма 2" and c2["opening_balance"] == 100000.5 and c2["opening_balance_date"] == "2026-09-01"
    c3 = client.patch("/company", json={"opening_balance": None, "opening_balance_date": None}).json()
    assert "opening_balance" not in c3
    assert client.patch("/company", json={"currency": "USD"}).json()["currency"] == "USD"  # данных нет — можно
    r = client.patch("/company", json={})
    assert r.status_code == 422


def test_profile_r13_versions_and_card(client, user, engine):
    c = make_company(client)
    r = client.get("/profile")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = client.put("/profile/answers", json={"answers": {"q03_channels": ["телепатия"]}})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "answers.q03_channels"

    # незавершённая версия правится на месте
    p = client.put("/profile/answers", json={"answers": {"q01_customer_type": "b2c"}}).json()
    assert p["version"] == 1 and p["is_complete"] is False and p["company_id"] == c["company_id"]
    t1 = p["updated_at"]
    p = client.put("/profile/answers", json={"answers": {"q02_value_drivers": ["quality", "price"]}}).json()
    assert p["version"] == 1 and p["answers"]["q01_customer_type"] == "b2c"          # слияние ключей
    assert p["answers"]["q02_value_drivers"] == ["price", "quality"]                  # порядок кодов Ч5
    assert p["updated_at"] >= t1 and p["card_source"] == "template"
    r = client.post("/profile/card/generate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "profile_incomplete"

    p = client.put("/profile/answers", json={"answers": FULL}).json()
    assert p["version"] == 1 and p["is_complete"] is True and p["answers"]["q06_key_resources"] is None
    # повтор тех же данных ничего не меняет
    assert client.put("/profile/answers", json={"answers": FULL}).json()["version"] == 1

    card = client.post("/profile/card/generate").json()
    assert 1 <= len(card["card_text"]) <= 800 and card["card_source"] in ("template", "llm")
    with engine.connect() as conn:
        n = conn.execute(text("SELECT count(*) FROM llm_call_log WHERE company_id = :c AND task = 'card'"),
                         {"c": c["company_id"]}).scalar_one()
    assert n == 1
    p = client.put("/profile/card", json={"card_text": card["card_text"], "card_source": card["card_source"]}).json()
    assert p["version"] in (1, 2)
    p = client.put("/profile/card", json={"card_text": "Своя карточка", "card_source": "user"}).json()
    v_user = p["version"]
    assert p["card_text"] == "Своя карточка" and p["card_source"] == "user" and v_user >= 2  # завершённая неизменяема
    # ответы меняются — ручная карточка не затирается, версия + 1
    p = client.put("/profile/answers", json={"answers": {"q08_supplier_dependency": "several"}}).json()
    assert p["version"] == v_user + 1 and p["card_text"] == "Своя карточка" and p["card_source"] == "user"
    r = client.put("/profile/card", json={"card_text": "x" * 801, "card_source": "user"})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "card_text"

    vs = client.get("/profile/versions").json()
    assert [v["version"] for v in vs] == sorted([v["version"] for v in vs], reverse=True)
    assert vs[0]["version"] == p["version"] and vs[-1]["version"] == 1
    old = client.get("/profile/versions/1").json()
    assert old["version"] == 1 and old["answers"]["q08_supplier_dependency"] == "one"
    for bad in ("999", "abc", "0"):
        r = client.get(f"/profile/versions/{bad}")
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_card_without_profile_and_company_rename_refreshes_template_card(client, user):
    make_company(client, name="Старое")
    r = client.put("/profile/card", json={"card_text": "x", "card_source": "user"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "profile_incomplete"
    p = client.put("/profile/answers", json={"answers": FULL}).json()
    assert "Старое" in p["card_text"]
    client.patch("/company", json={"name": "Новое"})
    p2 = client.get("/profile").json()
    assert p2["name"] == "Новое" and "Новое" in p2["card_text"] and p2["version"] == p["version"] + 1


def test_profile_requires_company(client, user):
    r = client.get("/profile")
    assert r.status_code == 404
    r = client.put("/profile/answers", json={"answers": FULL})
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
