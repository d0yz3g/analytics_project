"""Три вымышленных бизнеса для примеров карточки и тестов.

company_id — фиксированные UUID (контракт требует UUID), чтобы примеры
проходили contracts/business_profile.schema.json.
"""
from __future__ import annotations

EXAMPLES: dict[str, dict] = {
    # Пример из Приложения А (ответы подобраны под его текст)
    "sladkiy_den": {
        "company_id": "11111111-1111-4111-8111-111111111111",
        "name": "Сладкий день",
        "industry": "кондитерская",
        "currency": "KZT",
        "answers": {
            "q01_customer_type": "b2c",
            "q02_value_drivers": ["quality", "uniqueness"],
            "q03_channels": ["offline", "social"],
            "q04_relationship": "repeat",
            "q05_revenue_model": ["sale"],
            "q06_key_resources": ["staff", "capital"],
            "q07_core_activity": "production",
            "q08_supplier_dependency": "several",
            "q09_top_costs": ["purchase", "payroll", "rent"],
        },
    },
    # Оптовая торговля, клиенты-компании, договоры
    "stroysnab": {
        "company_id": "22222222-2222-4222-8222-222222222222",
        "name": "СтройСнаб",
        "industry": "оптовая торговля стройматериалами",
        "currency": "KZT",
        "answers": {
            "q01_customer_type": "b2b",
            "q02_value_drivers": ["price", "speed"],
            "q03_channels": ["partners", "direct"],
            "q04_relationship": "contract",
            "q05_revenue_model": ["sale"],
            "q06_key_resources": ["stock", "capital"],
            "q07_core_activity": "trade",
            "q08_supplier_dependency": "one",
            "q09_top_costs": ["purchase", "logistics", "payroll"],
        },
    },
    # Услуги, часть ответов «Затрудняюсь ответить»
    "kontur": {
        "company_id": "33333333-3333-4333-8333-333333333333",
        "name": "Контур",
        "industry": "студия дизайна интерьеров",
        "currency": "RUB",
        "answers": {
            "q01_customer_type": "both",
            "q02_value_drivers": ["custom", "service", "uniqueness"],
            "q03_channels": ["social", "direct"],
            "q04_relationship": "one_time",
            "q05_revenue_model": ["fees"],
            "q06_key_resources": ["staff", "brand_tech"],
            "q07_core_activity": "services",
            "q08_supplier_dependency": None,
            "q09_top_costs": ["payroll", "marketing", "rent"],
        },
    },
}
