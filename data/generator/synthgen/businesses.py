"""Пять условных бизнесов. Все названия компаний, клиентов, поставщиков вымышлены.

Каждый бизнес: META (компания, профиль q01-q09, карта категорий, внесённые
проблемы, нормальные события, формат выгрузки) и build(rngs, with_problems).
Параметры проблем берутся из META, поэтому описание в эталоне и код внесения
не могут разойтись.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .engine import (OrderSpec, Product, Segment, calendar, daily_cash_inflow, delayed_payments, dow_vec,
                     drop_orders, boost, fixed_monthly, month_noise, one_off, order_sales,
                     pct_of_sales_weekly, platform_payouts, pos_daily_sales, price_index,
                     quarterly_tax, scale_money, scale_unit_cost, season_vec, thin,
                     trend_factor, weekly_purchases)

START, END = "2024-01-01", "2026-10-31"
END_TS = pd.Timestamp(END)
FLAT = [1.0] * 12


def _in(df, start, end=None):
    m = df["date"] >= pd.Timestamp(start)
    if end:
        m &= df["date"] <= pd.Timestamp(end)
    return m.to_numpy()


# =====================================================================
# 1. Кофейня (b2c, услуги, касса без клиентов) — sales_drop: обвал канала доставки
# =====================================================================
COFFEE = {
    "id": "coffee",
    "title_ru": "Кофейня у дома",
    "company": {"name": "Кофейня «Утро» [условная]", "industry": "Общепит: кофейня",
                "currency": "KZT", "opening_balance": 6_000_000.00, "opening_balance_date": "2023-12-31"},
    "profile": {
        "q01_customer_type": "b2c", "q02_value_drivers": ["quality", "speed"],
        "q03_channels": ["offline", "partners"], "q04_relationship": "repeat",
        "q05_revenue_model": ["sale"], "q06_key_resources": ["staff", "equipment"],
        "q07_core_activity": "services", "q08_supplier_dependency": "several",
        "q09_top_costs": ["purchase", "payroll", "rent"]},
    "card_text": ("Кофейня в жилом квартале: напитки и выпечка для жителей района. Ценность для гостя: "
                  "качество кофе и скорость обслуживания. Продажи в зале, навынос и через агрегатор доставки. "
                  "Гости возвращаются регулярно, разовых контрактов нет. Выручка от продажи напитков и еды. "
                  "Ключевые ресурсы: бариста и кофейное оборудование. Несколько поставщиков (обжарщик, молоко, "
                  "выпечка, упаковка). Основные расходы: закупки, зарплата, аренда."),
    "category_map": [
        ("in", "Выручка (касса и карты)", "revenue"),
        ("in", "Выплаты агрегатора доставки", "revenue"),
        ("out", "Закупка сырья и выпечки", "cogs"),
        ("out", "Комиссия агрегатора", "opex"),
        ("out", "Аренда помещения", "opex"),
        ("out", "Зарплата", "opex"),
        ("out", "Налоги и взносы с ФОТ", "tax"),
        ("out", "Коммунальные услуги", "opex"),
        ("out", "Реклама и продвижение", "opex"),
        ("out", "Эквайринг и банк", "opex"),
        ("out", "Налог по упрощённой декларации", "tax"),
        ("out", "Вывод средств собственником", "financing"),
    ],
    "problems": [{
        "problem_id": "coffee_sales_drop_delivery",
        "acceptable_factors": ["volume"],
        "problem_type": "sales_drop",
        "period": "2026-08",
        "baselines": [("2026-07", "prev_period"), ("2025-08", "same_period_last_year")],
        "start": "2026-08-01", "end": None,
        "where": {"dimension": "channel", "member": "Доставка (агрегатор)"},
        "mechanism": "volume_thinning",
        "magnitude": {"keep_share": 0.35},
        "expected_factor": "volume",
        "headline_metric": "revenue",
        "description_ru": ("С 1 августа 2026 продажи через агрегатор доставки упали до 35% от обычного объёма "
                           "(условно: кофейню понизили в выдаче агрегатора). Зал и навынос не затронуты, цены не менялись."),
    }],
    "normal_events": [
        {"code": "summer_cold_drinks", "period": "2026-07",
         "text_ru": "Летом горячие напитки проседают, холодные растут; это сезонность, а не проблема."},
        {"code": "price_revision", "period": "2026-01",
         "text_ru": "Плановое повышение цен на 6% с 1 января каждого года; рост среднего чека в январе ожидаем."},
    ],
    "upload": {"format": "csv", "headers": "contract", "split": "year"},
}

COFFEE_SEASONS = {
    "hot": [1.08, 1.06, 1.02, 0.98, 0.94, 0.85, 0.80, 0.82, 0.97, 1.05, 1.08, 1.12],
    "cold": [0.15, 0.15, 0.35, 0.70, 1.30, 1.90, 2.10, 2.00, 1.00, 0.45, 0.25, 0.20],
    "flat": FLAT,
}
COFFEE_PRODUCTS = [
    Product("Американо", 900, 0.22, 34, "hot", "Обжарщик «Зерно»"),
    Product("Капучино", 1300, 0.28, 52, "hot", "Обжарщик «Зерно»"),
    Product("Латте", 1400, 0.29, 44, "hot", "Обжарщик «Зерно»"),
    Product("Раф", 1600, 0.30, 18, "hot", "Молочная ферма «Сауле»"),
    Product("Какао", 1100, 0.30, 10, "hot", "Молочная ферма «Сауле»"),
    Product("Чай в чайнике", 1200, 0.15, 14, "hot", "Упаковка и чай «Опт-Пак»"),
    Product("Лимонад домашний", 1300, 0.25, 12, "cold", "Упаковка и чай «Опт-Пак»"),
    Product("Айс-латте", 1500, 0.28, 10, "cold", "Обжарщик «Зерно»"),
    Product("Круассан", 900, 0.40, 26, "flat", "Пекарня «Нан»"),
    Product("Сэндвич с курицей", 1900, 0.42, 16, "flat", "Пекарня «Нан»"),
    Product("Чизкейк", 1600, 0.38, 12, "flat", "Пекарня «Нан»"),
    Product("Сырники", 1800, 0.35, 10, "flat", "Молочная ферма «Сауле»"),
]
COFFEE_CHANNELS = {"Зал": 0.48, "Навынос": 0.30, "Доставка (агрегатор)": 0.22}


def build_coffee(rngs, with_problems: bool):
    days = calendar(START, END)
    base = (trend_factor(days, 0.07) * dow_vec(days, [0.9, 0.92, 0.95, 0.97, 1.05, 1.18, 1.08])
            * month_noise(rngs("month_noise"), days, 0.025))
    pidx = price_index(days, 0.06)
    sales = pos_daily_sales(rngs("sales"), days, COFFEE_PRODUCTS, COFFEE_CHANNELS, COFFEE_SEASONS, base, pidx)
    if with_problems:
        p = COFFEE["problems"][0]
        mask = _in(sales, p["start"]) & (sales["channel"] == p["where"]["member"]).to_numpy()
        sales = thin(sales, mask, p["magnitude"]["keep_share"], rngs("inject:" + p["problem_id"]))

    rm = rngs("money")
    cash_mask = (sales["channel"] != "Доставка (агрегатор)").to_numpy()
    money = [
        daily_cash_inflow(sales, cash_mask, "Выручка (касса и карты)"),
        platform_payouts(sales, ~cash_mask, "Агрегатор доставки «Жеткiз»", 7, 3, 0.25, END_TS,
                         "Выплаты агрегатора доставки", "Комиссия агрегатора", "2024-01-07"),
        weekly_purchases(sales, COFFEE_PRODUCTS, rm, "Закупка сырья и выпечки"),
        fixed_monthly(days, rm, "Аренда помещения", "ИП Арендодатель «Квартал»", 650_000, 3, 0.08),
        fixed_monthly(days, rm, "Зарплата", None, 2_300_000, 10, 0.10, 0.02, (0.5, 0.5), (10, 25)),
        fixed_monthly(days, rm, "Налоги и взносы с ФОТ", "Налоговый орган", 2_300_000 * 0.21, 25, 0.10, 0.02),
        fixed_monthly(days, rm, "Коммунальные услуги", "Энергосбыт", 140_000, 15, 0.05, 0.12),
        fixed_monthly(days, rm, "Реклама и продвижение", "Рекламное агентство «Тренд»", 120_000, 7, 0.0, 0.2),
        pct_of_sales_weekly(sales, cash_mask, 0.012, rm, "Эквайринг и банк", "Банк «Береке-Пэй»", END_TS, 0.02),
        quarterly_tax(sales, 0.03, END_TS, "Налог по упрощённой декларации"),
        fixed_monthly(days, rm, "Вывод средств собственником", "Собственник", 2_400_000, 28, 0.08, 0.1),
    ]
    return sales, money


# =====================================================================
# 2. Стройматериалы (b2b+b2c, торговля) — profit_drop: подорожание у ключевого поставщика
# =====================================================================
STROY = {
    "id": "stroymat",
    "title_ru": "Магазин и склад стройматериалов",
    "company": {"name": "ТОО «СтройДом-Сервис» [условное]", "industry": "Торговля: строительные материалы",
                "currency": "KZT", "opening_balance": 80_000_000.00, "opening_balance_date": "2023-12-31"},
    "profile": {
        "q01_customer_type": "both", "q02_value_drivers": ["price", "speed"],
        "q03_channels": ["offline", "direct"], "q04_relationship": "repeat",
        "q05_revenue_model": ["sale"], "q06_key_resources": ["stock", "capital"],
        "q07_core_activity": "trade", "q08_supplier_dependency": "one",
        "q09_top_costs": ["purchase", "payroll", "logistics"]},
    "card_text": ("Магазин и склад стройматериалов: продажи частным покупателям в магазине и строительным "
                  "компаниям через менеджеров с отсрочкой платежа. Ценность: низкая цена и быстрая отгрузка. "
                  "Клиенты возвращаются повторно. Выручка от продажи товара. Ключевые ресурсы: складской запас "
                  "и оборотные деньги. Сильная зависимость от одного поставщика цемента и сухих смесей. "
                  "Основные расходы: закупки, зарплата, логистика."),
    "category_map": [
        ("in", "Выручка магазина", "revenue"),
        ("in", "Оплата от покупателей", "revenue"),
        ("out", "Закупка товара", "cogs"),
        ("out", "Аренда склада", "opex"),
        ("out", "Зарплата", "opex"),
        ("out", "Налоги и взносы с ФОТ", "tax"),
        ("out", "Доставка и ГСМ", "opex"),
        ("out", "Коммунальные услуги", "opex"),
        ("out", "Налог по упрощённой декларации", "tax"),
        ("out", "Покупка погрузчика", "capex"),
        ("out", "Вывод средств собственником", "financing"),
    ],
    "problems": [{
        "problem_id": "stroymat_profit_drop_supplier_price",
        "acceptable_factors": ["cogs"],
        "problem_type": "profit_drop",
        "period": "2026-06",
        "baselines": [("2026-05", "prev_period"), ("2025-06", "same_period_last_year")],
        "start": "2026-06-01", "end": None,
        "where": {"dimension": "counterparty", "member": "Завод «ЦементСнаб»",
                  "products": ["Цемент М500, мешок 50 кг", "Смесь штукатурная, мешок 30 кг",
                               "Клей плиточный, мешок 25 кг", "Газоблок 600×300×200"]},
        "mechanism": "unit_cost_increase",
        "magnitude": {"unit_cost_factor": 1.15},
        "expected_factor": "cogs",
        "headline_metric": "profit",
        "description_ru": ("С 1 июня 2026 завод «ЦементСнаб» поднял закупочные цены на 15% на цемент, смеси, клей "
                           "и газоблок. Продажные цены не менялись, объём продаж не менялся: падает валовая маржа "
                           "и прибыль."),
    }],
    "normal_events": [
        {"code": "winter_low_season", "period": "2026-01",
         "text_ru": "Зимой продажи стройматериалов падают почти вдвое к лету; к тому же месяцу прошлого года падения нет."},
        {"code": "capex_loader", "period": "2025-04",
         "text_ru": "Разовая покупка погрузчика (capex) в апреле 2025; это не рост операционных расходов."},
        {"code": "returns", "period": None,
         "text_ru": "Около 1% розничных продаж это возвраты: отрицательные quantity и amount, допустимы по контракту; у возврата свой номер заказа (ВЗ-)."},
    ],
    "upload": {"format": "xlsx", "headers": "contract", "split": "year"},
    # заказ: чек магазина (несколько позиций) или расходная накладная клиенту
    "orders": OrderSpec(prefix={"Магазин": "Ч-", "Прямые продажи (менеджер)": "РН-", "*": "З-"},
                        join_customer=0.85, join_anon=0.45, return_prefix="ВЗ-"),
}

STROY_SEASONS = {"build": [0.45, 0.50, 0.75, 1.05, 1.25, 1.35, 1.40, 1.35, 1.15, 0.95, 0.70, 0.50],
                 "flat": FLAT}
CEMENT = "Завод «ЦементСнаб»"
STROY_PRODUCTS = [
    Product("Цемент М500, мешок 50 кг", 3200, 0.76, 14, "build", CEMENT, 18),
    Product("Смесь штукатурная, мешок 30 кг", 2900, 0.74, 9, "build", CEMENT, 12),
    Product("Клей плиточный, мешок 25 кг", 3100, 0.73, 7, "build", CEMENT, 8),
    Product("Газоблок 600×300×200", 650, 0.75, 6, "build", CEMENT, 90),
    Product("Кирпич облицовочный", 120, 0.72, 4, "build", "Кирпичный завод «Керамика»", 400),
    Product("Песок, м³", 9000, 0.70, 5, "build", "ТОО «КарьерСервис»", 3, 0.5),
    Product("Щебень, м³", 11000, 0.70, 4, "build", "ТОО «КарьерСервис»", 3, 0.5),
    Product("Арматура 12 мм, м", 380, 0.78, 5, "build", "ТОО «МеталлТорг»", 120),
    Product("Профлист, лист", 5200, 0.77, 4, "build", "ТОО «МеталлТорг»", 10),
    Product("Гипсокартон, лист", 3600, 0.72, 6, "flat", "ТОО «ОтделкаОпт»", 12),
    Product("Краска фасадная 15 л", 18000, 0.68, 3, "build", "ТОО «ОтделкаОпт»", 2),
    Product("Утеплитель, упаковка", 9500, 0.71, 4, "build", "ТОО «ОтделкаОпт»", 5),
    Product("Пена монтажная", 2400, 0.62, 6, "flat", "ТОО «ОтделкаОпт»", 3),
    Product("Саморезы, кг", 2200, 0.60, 5, "flat", "ТОО «МеталлТорг»", 2),
]
STROY_CLIENTS = [f"ТОО «{n}»" for n in [
    "Алтын-Курылыс", "БетонПро", "Жана Уй", "Север-Строй", "Капитал Монтаж", "Астана-Ремонт",
    "ДомСтрой Плюс", "Нур-Девелопмент", "Мега-Фасад", "ЭкоДом", "Арман-Строй", "Стандарт Билд",
    "Кровля-Мастер", "ПрофРемонт", "Казахстан Инжиниринг", "Береке-Строй", "Тау-Курылыс",
    "Мастер-Отделка", "Сити-Билд", "Байтерек Строй"]]


def build_stroymat(rngs, with_problems: bool):
    days = calendar(START, END)
    base = (trend_factor(days, 0.05) * dow_vec(days, [1.05, 1.05, 1.05, 1.05, 1.1, 1.15, 0.55])
            * month_noise(rngs("month_noise"), days, 0.03) * season_vec(days, STROY_SEASONS["build"]))
    pidx = price_index(days, 0.07)
    r = rngs("clients")
    w = (1 / np.arange(1, len(STROY_CLIENTS) + 1) ** 0.9)
    delays = {c: int(d) for c, d in zip(STROY_CLIENTS, r.choice([7, 14, 21, 30], len(STROY_CLIENTS)))}
    segs = [
        Segment("none", 0.68, channels={"Магазин": 1.0}),
        Segment("named", 0.32, names=STROY_CLIENTS, weights=list(w),
                channels={"Прямые продажи (менеджер)": 1.0}, qty_mult=4.0),
    ]
    sales = order_sales(rngs("sales"), days, STROY_PRODUCTS, segs, 42, {"build": FLAT, "flat": FLAT}, base, pidx)
    # возвраты: ~1% розничных строк становятся отрицательными
    rr = rngs("returns")
    retail = sales["customer"].isna().to_numpy()
    ret = retail & (rr.random(len(sales)) < 0.01)
    sales.loc[ret, "quantity"] = -sales.loc[ret, "quantity"]
    sales["amount"] = np.round(sales["quantity"] * sales["price"], 2)

    if with_problems:
        p = STROY["problems"][0]
        mask = _in(sales, p["start"]) & sales["product"].isin(p["where"]["products"]).to_numpy()
        sales = scale_unit_cost(sales, mask, p["magnitude"]["unit_cost_factor"])

    rm = rngs("money")
    money = [
        daily_cash_inflow(sales, retail_mask(sales), "Выручка магазина"),
        delayed_payments(sales, ~retail_mask(sales), delays, rngs("pay_noise"), END_TS, "Оплата от покупателей", 4),
        weekly_purchases(sales, STROY_PRODUCTS, rm, "Закупка товара"),
        fixed_monthly(days, rm, "Аренда склада", "ТОО «Логистик-Парк»", 1_800_000, 5, 0.08),
        fixed_monthly(days, rm, "Зарплата", None, 5_200_000, 10, 0.10, 0.02, (0.5, 0.5), (10, 25)),
        fixed_monthly(days, rm, "Налоги и взносы с ФОТ", "Налоговый орган", 5_200_000 * 0.21, 25, 0.10, 0.02),
        pct_of_sales_weekly(sales, np.ones(len(sales), bool), 0.025, rm, "Доставка и ГСМ", "АЗС и перевозчики", END_TS),
        fixed_monthly(days, rm, "Коммунальные услуги", "Энергосбыт", 260_000, 15, 0.05, 0.15),
        quarterly_tax(sales, 0.03, END_TS, "Налог по упрощённой декларации"),
        one_off("2025-04-14", 8_500_000, "out", "Покупка погрузчика", "ТОО «ТехноМаш»"),
        fixed_monthly(days, rm, "Вывод средств собственником", "Собственник", 7_500_000, 28, 0.08, 0.1),
    ]
    return sales, money


def retail_mask(sales):
    return sales["customer"].isna().to_numpy()


# =====================================================================
# 3. Digital-агентство (b2b, услуги, абонементы) — cash_gap: крупный клиент перестал платить
# =====================================================================
AG = {
    "id": "agency",
    "title_ru": "Digital-агентство",
    "company": {"name": "ТОО «Пиксель Медиа» [условное]", "industry": "Услуги: маркетинг и разработка сайтов",
                "currency": "KZT", "opening_balance": None, "opening_balance_date": "2023-12-31"},
    "profile": {
        "q01_customer_type": "b2b", "q02_value_drivers": ["custom", "service"],
        "q03_channels": ["direct", "partners"], "q04_relationship": "contract",
        "q05_revenue_model": ["subscription", "fees"], "q06_key_resources": ["staff", "brand_tech"],
        "q07_core_activity": "services", "q08_supplier_dependency": "none",
        "q09_top_costs": ["payroll", "rent", "marketing"]},
    "card_text": ("Агентство ведёт рекламу и разрабатывает сайты для компаний. Ценность: индивидуальные решения "
                  "и сервис. Клиенты приходят напрямую и через партнёров, работа идёт по договорам: ежемесячное "
                  "сопровождение по абонементу и разовые проекты. Ключевые ресурсы: команда и наработки. "
                  "Зависимости от поставщиков нет. Основные расходы: зарплата, аренда офиса, продвижение."),
    "category_map": [
        ("in", "Оплата от клиентов", "revenue"),
        ("out", "Зарплата", "opex"),
        ("out", "Налоги и взносы с ФОТ", "tax"),
        ("out", "Аренда офиса", "opex"),
        ("out", "Подписки на сервисы", "opex"),
        ("out", "Продвижение агентства", "opex"),
        ("out", "Подрядчики", "cogs"),
        ("out", "Налог по упрощённой декларации", "tax"),
        ("out", "Дивиденды собственнику", "financing"),
    ],
    "problems": [{
        "problem_id": "agency_cash_gap_client_nonpayment",
        "acceptable_factors": ["inflow"],
        "problem_type": "cash_gap",
        "period": None,  # вычисляется: первый месяц с отрицательным остатком
        "baselines": "auto",
        "start": "2026-04-30", "end": None,
        "where": {"dimension": "counterparty", "member": "ТОО «Альфа Ритейл Групп»"},
        "mechanism": "payment_delay",
        "magnitude": {"extra_delay_days": 150},
        "expected_factor": "inflow",
        "headline_metric": "cash_balance",
        "description_ru": ("Крупнейший клиент (около 30% выручки) с актов апреля 2026 перестал платить вовремя: оплаты "
                           "сдвинуты на 150 дней и в горизонт данных не попадают. Работы и акты продолжаются, "
                           "выручка по продажам не падает, а деньги заканчиваются."),
    }],
    "normal_events": [
        {"code": "bonus_december", "period": "2025-12",
         "text_ru": "Годовая премия команде в декабре: разовый рост зарплатных выплат."},
        {"code": "quarterly_dividends", "period": None,
         "text_ru": "Собственник ежеквартально выводит дивиденды (financing), это не операционный расход."},
    ],
    "upload": {"format": "csv", "headers": "contract", "split": "none"},
    # заказ = счёт клиенту на дату акта
    "orders": OrderSpec(prefix={"*": "СЧ-"}, join_customer=1.0, width=5),
    "cash_target": {"month": "2026-06", "months_of_out": 1.0, "min_months_of_out": 0.3},
}

AG_CLIENTS = {  # клиент: (абонемент в месяц в 2024, отсрочка дней, канал)
    "ТОО «Альфа Ритейл Групп»": (2_900_000, 30, "Прямой договор"),
    "ТОО «Дента-Клиник»": (900_000, 15, "Прямой договор"),
    "ТОО «Автоцентр Восток»": (1_100_000, 20, "Партнёр-реселлер"),
    "ИП «Цветочная лавка»": (350_000, 10, "Прямой договор"),
    "ТОО «ФитнесЛайф»": (700_000, 15, "Прямой договор"),
    "ТОО «ЭдуКидс»": (550_000, 20, "Партнёр-реселлер"),
    "ТОО «Строй-Инвест»": (800_000, 30, "Прямой договор"),
    "ТОО «ГастроМаркет»": (650_000, 15, "Прямой договор"),
    "ТОО «Медтехника Плюс»": (750_000, 25, "Партнёр-реселлер"),
    "ИП «Студия красоты Айым»": (300_000, 10, "Прямой договор"),
    "ТОО «Логистик Про»": (600_000, 20, "Прямой договор"),
}


def build_agency(rngs, with_problems: bool, opening_override=None):
    days = calendar(START, END)
    r = rngs("sales")
    rows = []
    months = pd.period_range(START, END, freq="M")
    names = list(AG_CLIENTS)
    for i, m in enumerate(months):
        act = m.end_time.normalize()
        idx = (1.08) ** (m.year - 2024)
        for c in names:
            base, _, ch = AG_CLIENTS[c]
            rows.append((act, "Сопровождение рекламы (абонемент)", 1.0, round(base * idx, 0), c, ch))
        # разовые проекты: часы разработки
        for _ in range(r.poisson(1.6)):
            c = names[int(r.integers(1, len(names)))]
            hours = float(r.integers(40, 200))
            rows.append((act - pd.Timedelta(days=int(r.integers(0, 20))), "Разработка сайта, час",
                         hours, round(12_000 * idx, 0), c, AG_CLIENTS[c][2]))
    sales = pd.DataFrame(rows, columns=["date", "product", "quantity", "price", "customer", "channel"])
    sales["unit_cost"] = np.nan
    sales["amount"] = np.round(sales["quantity"] * sales["price"], 2)
    sales = sales.sort_values(["date", "product", "customer"], kind="stable").reset_index(drop=True)

    p = AG["problems"][0]
    def extra(s):
        if not with_problems:
            return np.zeros(len(s), int)
        hit = (s["customer"] == p["where"]["member"]).to_numpy() & (s["date"] >= pd.Timestamp(p["start"])).to_numpy()
        return np.where(hit, p["magnitude"]["extra_delay_days"], 0)

    delays = {c: v[1] for c, v in AG_CLIENTS.items()}
    rm = rngs("money")
    payroll = 6_900_000
    money = [
        delayed_payments(sales, np.ones(len(sales), bool), delays, rngs("pay_noise"), END_TS,
                         "Оплата от клиентов", 5, extra),
        fixed_monthly(days, rm, "Зарплата", None, payroll, 10, 0.08, 0.01, (0.5, 0.5), (10, 25)),
        fixed_monthly(days, rm, "Налоги и взносы с ФОТ", "Налоговый орган", payroll * 0.21, 25, 0.08, 0.01),
        fixed_monthly(days, rm, "Аренда офиса", "БЦ «Нурлы Тау»", 750_000, 5, 0.06),
        fixed_monthly(days, rm, "Подписки на сервисы", "Зарубежные SaaS-сервисы", 380_000, 12, 0.05, 0.08),
        fixed_monthly(days, rm, "Продвижение агентства", "Рекламные площадки", 300_000, 18, 0.0, 0.25),
        fixed_monthly(days, rm, "Подрядчики", "Фрилансеры", 600_000, 20, 0.05, 0.3),
        quarterly_tax(sales, 0.03, END_TS, "Налог по упрощённой декларации"),
        one_off("2024-12-20", 3_500_000, "out", "Зарплата", None),
        one_off("2025-12-19", 3_800_000, "out", "Зарплата", None),
    ]
    for q in pd.period_range(START, END, freq="Q"):
        dt = (q.end_time + pd.Timedelta(days=10)).normalize()
        if dt <= END_TS:
            amt = {2024: 1_000_000, 2025: 5_000_000, 2026: 6_500_000}[q.year]
            money.append(one_off(dt.strftime("%Y-%m-%d"), amt, "out", "Дивиденды собственнику", "Собственник"))
    return sales, money


# =====================================================================
# 4. Мебельный цех (b2c+b2b, производство) — cost_growth: логистика и реклама на маркетплейсе
# =====================================================================
MEBEL = {
    "id": "mebel",
    "title_ru": "Мебельный цех",
    "company": {"name": "ИП «Мебель-Цех Арман» [условное]", "industry": "Производство мебели на заказ",
                "currency": "KZT", "opening_balance": 18_000_000.00, "opening_balance_date": "2023-12-31"},
    "profile": {
        "q01_customer_type": "both", "q02_value_drivers": ["quality", "custom"],
        "q03_channels": ["marketplace", "social", "offline"], "q04_relationship": "one_time",
        "q05_revenue_model": ["sale"], "q06_key_resources": ["equipment", "staff"],
        "q07_core_activity": "production", "q08_supplier_dependency": "several",
        "q09_top_costs": ["purchase", "payroll", "logistics"]},
    "card_text": ("Цех изготавливает корпусную мебель для частных покупателей и небольших компаний. Ценность: "
                  "качество и изготовление под размер. Продажи через маркетплейс, соцсети и шоурум. Покупки чаще "
                  "разовые. Выручка от продажи мебели. Ключевые ресурсы: станки и мастера. Несколько поставщиков "
                  "материалов и фурнитуры. Основные расходы: материалы, зарплата, доставка."),
    "category_map": [
        ("in", "Выплаты маркетплейса", "revenue"),
        ("in", "Оплаты покупателей (Kaspi/карта)", "revenue"),
        ("in", "Оплата от юрлиц", "revenue"),
        ("out", "Материалы и фурнитура", "cogs"),
        ("out", "Комиссия маркетплейса", "opex"),
        ("out", "Логистика и доставка", "opex"),
        ("out", "Реклама на маркетплейсе", "opex"),
        ("out", "Таргетированная реклама", "opex"),
        ("out", "Аренда цеха", "opex"),
        ("out", "Аренда шоурума", "opex"),
        ("out", "Зарплата", "opex"),
        ("out", "Налоги и взносы с ФОТ", "tax"),
        ("out", "Электроэнергия", "opex"),
        ("out", "Налог по упрощённой декларации", "tax"),
        ("out", "Покупка станка ЧПУ", "capex"),
        ("in", "Кредит банка", "financing"),
        ("out", "Погашение кредита", "financing"),
    ],
    "problems": [{
        "problem_id": "mebel_cost_growth_logistics",
        "acceptable_factors": ["category_growth", "opex"],
        "problem_type": "cost_growth",
        "period": "2026-05",
        "baselines": [("2026-04", "prev_period"), ("2025-05", "same_period_last_year")],
        "start": "2026-05-01", "end": None,
        "where": {"dimension": "category", "member": "Логистика и доставка",
                  "secondary": {"category": "Реклама на маркетплейсе"}},
        "mechanism": "category_cost_scaling",
        "magnitude": {"Логистика и доставка": 1.8, "Реклама на маркетплейсе": 1.5},
        "expected_factor": "category_growth",
        "headline_metric": "opex",
        "description_ru": ("С мая 2026 транспортная компания подняла тарифы: расходы на логистику выросли на 80%; "
                           "одновременно реклама на маркетплейсе подорожала на 50%. Выручка и объёмы не менялись."),
    }],
    "normal_events": [
        {"code": "capex_cnc", "period": "2026-03",
         "text_ru": "Покупка станка ЧПУ за 9,5 млн (capex) в марте 2026 с кредитом банка: это не рост операционных расходов."},
        {"code": "loan", "period": "2026-03",
         "text_ru": "Кредит 6 млн (financing in) и ежемесячные погашения с апреля 2026."},
    ],
    "upload": {"format": "csv", "headers": "contract", "split": "half_year"},
    # заказ клиента; часть продаж шоурума оформлена без номера (проверка «строка без order_id = отдельная продажа»)
    "orders": OrderSpec(prefix={"Маркетплейс": "KM-", "Instagram": "IG-", "Шоурум": "ШР-",
                                "Прямой договор": "ДГ-", "*": "З-"},
                        join_customer=0.8, missing={"Шоурум": 0.10}, width=6),
}

MEBEL_SEASONS = {"furn": [0.75, 0.90, 1.15, 1.10, 1.00, 0.90, 0.80, 0.95, 1.15, 1.20, 1.15, 1.05]}
MEBEL_PRODUCTS = [
    Product("Шкаф-купе", 280_000, 0.52, 18, "furn", "ТОО «ЛДСП-Опт»"),
    Product("Кухонный гарнитур", 650_000, 0.50, 9, "furn", "ТОО «ЛДСП-Опт»"),
    Product("Кровать двуспальная", 190_000, 0.55, 14, "furn", "ТОО «Текстиль и поролон»"),
    Product("Комод", 95_000, 0.54, 16, "furn", "ТОО «ЛДСП-Опт»"),
    Product("Стол обеденный", 120_000, 0.53, 10, "furn", "ТОО «ЛДСП-Опт»"),
    Product("Стул", 28_000, 0.55, 8, "furn", "ТОО «Фурнитура-Центр»", 4),
    Product("Тумба прикроватная", 45_000, 0.55, 12, "furn", "ТОО «Фурнитура-Центр»", 2),
    Product("Стеллаж", 70_000, 0.53, 9, "furn", "ТОО «ЛДСП-Опт»"),
]
MEBEL_B2B = ["ТОО «Отель Нур»", "ТОО «Офис-Сервис»", "ТОО «Хостел Сити»", "ТОО «Кафе Достар»", "ТОО «Детсад Балапан»"]


def build_mebel(rngs, with_problems: bool):
    days = calendar(START, END)
    base = (trend_factor(days, 0.06) * dow_vec(days, [1.0, 1.0, 1.0, 1.0, 1.05, 1.15, 0.8])
            * month_noise(rngs("month_noise"), days, 0.03) * season_vec(days, MEBEL_SEASONS["furn"]))
    pidx = price_index(days, 0.07)
    segs = [
        Segment("anon", 0.90, channels={"Маркетплейс": 0.48, "Instagram": 0.30, "Шоурум": 0.22},
                prefix="К-", repeat_prob=0.06),
        Segment("named", 0.10, names=MEBEL_B2B, weights=[3, 2, 2, 1, 1],
                channels={"Прямой договор": 1.0}, qty_mult=3.0),
    ]
    sales = order_sales(rngs("sales"), days, MEBEL_PRODUCTS, segs, 5.5, {"furn": FLAT}, base, pidx)

    rm = rngs("money")
    mp = (sales["channel"] == "Маркетплейс").to_numpy()
    b2b = (sales["channel"] == "Прямой договор").to_numpy()
    money = [
        platform_payouts(sales, mp, "Маркетплейс «Kaspi-Маркет» [условный]", 14, 2, 0.12, END_TS,
                         "Выплаты маркетплейса", "Комиссия маркетплейса", "2024-01-14"),
        daily_cash_inflow(sales, ~mp & ~b2b, "Оплаты покупателей (Kaspi/карта)"),
        delayed_payments(sales, b2b, {c: 20 for c in MEBEL_B2B}, rngs("pay_noise"), END_TS, "Оплата от юрлиц"),
        weekly_purchases(sales, MEBEL_PRODUCTS, rm, "Материалы и фурнитура"),
        pct_of_sales_weekly(sales, np.ones(len(sales), bool), 0.06, rngs("logistics"), "Логистика и доставка",
                            "ТК «Быстрый путь»", END_TS, 0.06),
        pct_of_sales_weekly(sales, mp, 0.08, rngs("mp_ads"), "Реклама на маркетплейсе",
                            "Маркетплейс «Kaspi-Маркет» [условный]", END_TS, 0.08),
        fixed_monthly(days, rm, "Таргетированная реклама", "Рекламный кабинет соцсети", 450_000, 8, 0.05, 0.2),
        fixed_monthly(days, rm, "Аренда цеха", "ТОО «Промзона-7»", 1_200_000, 5, 0.08),
        fixed_monthly(days, rm, "Аренда шоурума", "ТРЦ «Керуен» [условный]", 800_000, 5, 0.08),
        fixed_monthly(days, rm, "Зарплата", None, 7_000_000, 10, 0.10, 0.03, (0.5, 0.5), (10, 25)),
        fixed_monthly(days, rm, "Налоги и взносы с ФОТ", "Налоговый орган", 7_000_000 * 0.21, 25, 0.10, 0.03),
        fixed_monthly(days, rm, "Электроэнергия", "Энергосбыт", 420_000, 15, 0.06, 0.12),
        quarterly_tax(sales, 0.03, END_TS, "Налог по упрощённой декларации"),
        one_off("2026-03-12", 6_000_000, "in", "Кредит банка", "Банк «Береке» [условный]"),
        one_off("2026-03-16", 9_500_000, "out", "Покупка станка ЧПУ", "ТОО «СтанкоИмпорт»"),
    ]
    for m in pd.period_range("2026-04", END, freq="M"):
        money.append(one_off(f"{m}-12", 560_000, "out", "Погашение кредита", "Банк «Береке» [условный]"))
    money_df = pd.concat(money, ignore_index=True)
    if with_problems:
        p = MEBEL["problems"][0]
        for cat, f in p["magnitude"].items():
            mask = (money_df["category"] == cat).to_numpy() & (money_df["date"] >= pd.Timestamp(p["start"])).to_numpy()
            money_df = scale_money(money_df, mask, f)
    return sales, [money_df]


# =====================================================================
# 5. Интернет-магазин косметики (b2c, торговля) — sales_drop через смену структуры (mix)
# =====================================================================
COSM = {
    "id": "cosmetics",
    "title_ru": "Интернет-магазин косметики",
    "company": {"name": "ТОО «Glow Shop KZ» [условное]", "industry": "Электронная торговля: косметика",
                "currency": "KZT", "opening_balance": 9_000_000.00, "opening_balance_date": "2023-12-31"},
    "profile": {
        "q01_customer_type": "b2c", "q02_value_drivers": ["price", "uniqueness"],
        "q03_channels": ["site", "marketplace", "social"], "q04_relationship": "repeat",
        "q05_revenue_model": ["sale"], "q06_key_resources": ["stock", "brand_tech"],
        "q07_core_activity": "trade", "q08_supplier_dependency": "several",
        "q09_top_costs": ["purchase", "marketing", "logistics"]},
    "card_text": ("Интернет-магазин корейской и европейской косметики для частных покупателей. Ценность: "
                  "доступная цена и редкий ассортимент. Продажи через собственный сайт, маркетплейс и соцсети. "
                  "Покупатели возвращаются за повторными покупками. Выручка от продажи товара. Ключевые ресурсы: "
                  "товарный запас и узнаваемый магазин. Несколько поставщиков. Основные расходы: закупки, "
                  "маркетинг, доставка."),
    "category_map": [
        ("in", "Поступления от платёжного сервиса", "revenue"),
        ("in", "Выплаты маркетплейса", "revenue"),
        ("out", "Закупка товара", "cogs"),
        ("out", "Комиссия маркетплейса", "opex"),
        ("out", "Комиссия платёжного сервиса", "opex"),
        ("out", "Курьерская доставка", "opex"),
        ("out", "Реклама", "opex"),
        ("out", "Аренда склада", "opex"),
        ("out", "Зарплата", "opex"),
        ("out", "Налоги и взносы с ФОТ", "tax"),
        ("out", "Налог по упрощённой декларации", "tax"),
        ("out", "Вывод средств собственником", "financing"),
    ],
    "problems": [{
        "problem_id": "cosmetics_sales_drop_premium_mix",
        "acceptable_factors": ["mix", "avg_check"],
        "problem_type": "sales_drop",
        "period": "2026-09",
        "baselines": [("2026-08", "prev_period"), ("2025-09", "same_period_last_year")],
        "start": "2026-09-01", "end": None,
        "where": {"dimension": "product", "member": "Сыворотка с витамином C, премиум",
                  "premium": ["Сыворотка с витамином C, премиум", "Крем ночной, премиум"],
                  "cheap": ["Маска тканевая", "Бальзам для губ", "Крем для рук"]},
        "mechanism": "mix_shift",
        "magnitude": {"premium_keep_share": 0.30, "cheap_extra": 0.25},
        "expected_factor": "mix",
        "headline_metric": "revenue",
        "description_ru": ("С сентября 2026 продажи двух премиальных товаров упали до 30% от обычного (условно: "
                           "конкурент демпингует), а дешёвые позиции выросли на 25%. Проданных единиц даже больше, "
                           "заказов меньше примерно на 14% (ушли заказы премиальных товаров), а выручка упала почти "
                           "на треть и средний чек примерно на 20%: проблема в структуре продаж."),
    }],
    "normal_events": [
        {"code": "december_peak", "period": "2025-12",
         "text_ru": "Предновогодний пик в декабре и провал в январе: сезонность."},
        {"code": "march_8", "period": "2026-03", "text_ru": "Всплеск продаж к 8 марта: сезонность."},
        {"code": "sunscreen_summer", "period": "2026-07", "text_ru": "Солнцезащитный крем продаётся летом."},
    ],
    "upload": {"format": "xlsx", "headers": "ru", "split": "year"},
    # заказ интернет-магазина: все позиции покупателя за день в одном канале
    "orders": OrderSpec(prefix={"Сайт": "GS-", "Маркетплейс": "KM-", "Instagram": "IG-", "*": "Z-"},
                        join_customer=1.0),
}

COSM_SEASONS = {
    "gift": [0.75, 1.00, 1.40, 0.95, 0.95, 0.90, 0.88, 0.92, 1.00, 1.05, 1.30, 1.80],
    "sun": [0.2, 0.2, 0.4, 0.8, 1.5, 2.2, 2.4, 1.8, 0.8, 0.3, 0.2, 0.2],
}
COSM_PRODUCTS = [
    Product("Сыворотка с витамином C, премиум", 18_900, 0.48, 12, "gift", "ТОО «K-Beauty Import»"),
    Product("Крем ночной, премиум", 16_500, 0.47, 10, "gift", "ТОО «Euro Cosmetics»"),
    Product("Сыворотка увлажняющая", 6_900, 0.45, 12, "gift", "ТОО «K-Beauty Import»"),
    Product("Тонер для лица", 4_900, 0.44, 11, "gift", "ТОО «K-Beauty Import»"),
    Product("Патчи для глаз", 5_400, 0.42, 9, "gift", "ТОО «K-Beauty Import»"),
    Product("Мицеллярная вода", 3_200, 0.46, 10, "gift", "ТОО «Euro Cosmetics»"),
    Product("Шампунь восстанавливающий", 3_800, 0.45, 8, "gift", "ТОО «Euro Cosmetics»"),
    Product("Солнцезащитный крем SPF50", 7_900, 0.45, 6, "sun", "ТОО «K-Beauty Import»"),
    Product("Крем для рук", 2_200, 0.40, 10, "gift", "ТОО «Euro Cosmetics»", 2),
    Product("Маска тканевая", 600, 0.35, 12, "gift", "ТОО «K-Beauty Import»", 5),
    Product("Бальзам для губ", 1_200, 0.38, 8, "gift", "ТОО «Euro Cosmetics»", 2),
]


def build_cosmetics(rngs, with_problems: bool):
    days = calendar(START, END)
    base = (trend_factor(days, 0.12) * dow_vec(days, [1.05, 1.0, 1.0, 1.02, 1.0, 0.95, 0.98])
            * month_noise(rngs("month_noise"), days, 0.03) * season_vec(days, COSM_SEASONS["gift"]))
    seasons_rel = {"gift": FLAT, "sun": [s / g for s, g in zip(COSM_SEASONS["sun"], COSM_SEASONS["gift"])]}
    pidx = price_index(days, 0.08)
    segs = [Segment("anon", 1.0, channels={"Сайт": 0.35, "Маркетплейс": 0.50, "Instagram": 0.15},
                    prefix="П-", repeat_prob=0.38)]
    sales = order_sales(rngs("sales"), days, COSM_PRODUCTS, segs, 95, seasons_rel, base, pidx)
    if with_problems:
        p = COSM["problems"][0]
        t = _in(sales, p["start"])
        prem = t & sales["product"].isin(p["where"]["premium"]).to_numpy()
        sales = drop_orders(sales, prem, p["magnitude"]["premium_keep_share"], rngs("inject:" + p["problem_id"]))
        t = _in(sales, p["start"])
        cheap = t & sales["product"].isin(p["where"]["cheap"]).to_numpy()
        sales = boost(sales, cheap, p["magnitude"]["cheap_extra"], rngs("inject2:" + p["problem_id"]))

    rm = rngs("money")
    mp = (sales["channel"] == "Маркетплейс").to_numpy()
    own = ~mp
    money = [
        platform_payouts(sales, mp, "Маркетплейс «Kaspi-Маркет» [условный]", 7, 2, 0.15, END_TS,
                         "Выплаты маркетплейса", "Комиссия маркетплейса", "2024-01-07"),
        platform_payouts(sales, own, "Платёжный сервис «PayKZ» [условный]", 1, 1, 0.025, END_TS,
                         "Поступления от платёжного сервиса", "Комиссия платёжного сервиса", "2024-01-01"),
        weekly_purchases(sales, COSM_PRODUCTS, rm, "Закупка товара"),
        pct_of_sales_weekly(sales, own, 0.05, rm, "Курьерская доставка", "Курьерская служба «Жылдам»", END_TS),
        fixed_monthly(days, rm, "Реклама", "Рекламный кабинет соцсети", 1_400_000, 3, 0.10, 0.15),
        fixed_monthly(days, rm, "Аренда склада", "ТОО «Склад-Сервис»", 450_000, 5, 0.08),
        fixed_monthly(days, rm, "Зарплата", None, 2_600_000, 10, 0.10, 0.02, (0.5, 0.5), (10, 25)),
        fixed_monthly(days, rm, "Налоги и взносы с ФОТ", "Налоговый орган", 2_600_000 * 0.21, 25, 0.10, 0.02),
        quarterly_tax(sales, 0.03, END_TS, "Налог по упрощённой декларации"),
        fixed_monthly(days, rm, "Вывод средств собственником", "Собственник", 3_800_000, 28, 0.12, 0.1),
    ]
    return sales, money


BUSINESSES = {
    "coffee": (COFFEE, build_coffee),
    "stroymat": (STROY, build_stroymat),
    "agency": (AG, build_agency),
    "mebel": (MEBEL, build_mebel),
    "cosmetics": (COSM, build_cosmetics),
}
