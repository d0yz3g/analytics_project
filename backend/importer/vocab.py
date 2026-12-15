"""Словарь заголовков и значений: синонимы полей, направления, пустые значения."""
from __future__ import annotations

import re

SALES_FIELDS = ("date", "product", "quantity", "amount", "customer", "channel", "unit_cost", "order_id", "unit_price", "currency")
MONEY_FIELDS = ("date", "amount", "direction", "category", "counterparty", "amount_in", "amount_out", "currency")
ALL_FIELDS = tuple(dict.fromkeys(SALES_FIELDS + MONEY_FIELDS))

# Обязательные поля. Для sales amount можно заменить парой unit_price+quantity,
# для money direction можно заменить знаком суммы или парой amount_in/amount_out.
REQUIRED = {"sales": ("date", "product", "amount"), "money": ("date", "amount")}

FIELD_LABEL_RU = {
    "date": "Дата", "product": "Товар", "quantity": "Количество", "amount": "Сумма",
    "customer": "Клиент", "channel": "Канал", "unit_cost": "Себестоимость единицы",
    "unit_price": "Цена за единицу", "direction": "Направление (приход/расход)",
    "category": "Категория", "counterparty": "Контрагент", "amount_in": "Приход (столбец)",
    "amount_out": "Расход (столбец)", "currency": "Валюта", "order_id": "Номер чека или заказа",
}

# Синонимы в нормализованном виде (norm_header). Порядок значения не имеет.
_RAW = {
    ("sales", "date"): ["date", "дата", "дата продажи", "дата заказа", "дата операции", "дата документа",
                        "дата отгрузки", "день", "order date", "invoice date", "invoicedate", "sale date", "дата чека"],
    ("sales", "product"): ["product", "товар", "продукт", "наименование", "номенклатура", "позиция",
                           "название", "название товара", "товарная позиция", "услуга", "item", "item name",
                           "description", "product name", "наименование товара", "блюдо", "изделие"],
    ("sales", "quantity"): ["quantity", "количество", "кол во", "колво", "qty", "шт", "количество шт",
                            "кол-во", "объем продаж", "units"],
    ("sales", "amount"): ["amount", "сумма", "сумма продажи", "выручка", "стоимость", "sales", "revenue",
                          "сумма заказа", "сумма продаж", "total", "total amount", "sum", "оборот", "сумма чека"],
    ("sales", "unit_price"): ["unit price", "unitprice", "price", "цена", "цена за единицу", "цена продажи", "цена ед"],
    ("sales", "customer"): ["customer", "клиент", "покупатель", "заказчик", "клиент покупатель", "customer id",
                            "customerid", "контрагент", "покупатель клиент"],
    ("sales", "channel"): ["channel", "канал", "канал продаж", "источник", "источник продаж", "sales channel", "точка продаж"],
    ("sales", "unit_cost"): ["unit cost", "unit_cost", "себестоимость", "себестоимость единицы", "себестоимость ед",
                             "закупочная цена", "cost", "cost price", "себестоимость за единицу"],
    ("money", "date"): ["date", "дата", "дата платежа", "дата операции", "дата документа", "дата проводки",
                        "дата транзакции", "payment date", "день"],
    ("money", "amount"): ["amount", "сумма", "сумма платежа", "сумма операции", "sum", "платеж", "платёж", "сумма оплаты"],
    ("money", "direction"): ["direction", "направление", "тип", "тип операции", "вид операции", "приход расход",
                             "операция", "движение", "вид движения", "тип платежа", "in out", "приход расход вид"],
    ("money", "category"): ["category", "категория", "статья", "статья расходов", "статья движения", "статья ддс",
                            "статья доходов", "вид расходов", "статья затрат", "категория расходов", "expense category"],
    ("money", "counterparty"): ["counterparty", "контрагент", "поставщик", "получатель", "плательщик", "организация",
                                "контрагент поставщик", "партнер", "поставщик получатель"],
    ("money", "amount_in"): ["приход", "поступление", "поступления", "доход", "приход сумма", "поступило", "income", "credit in"],
    ("money", "amount_out"): ["расход", "расходы", "списание", "выплата", "выплаты", "расход сумма", "списано", "expense", "outflow"],
    ("sales", "order_id"): ["номер чека", "номер заказа", "чек", "заказ", "накладная", "документ", "invoice", "order",
                            "invoice no", "invoiceno", "invoice number", "invoice id", "order id", "orderid", "order no",
                            "order number", "receipt", "receipt no", "check", "чек номер", "номер документа",
                            "номер накладной", "id заказа", "id чека", "no чека", "заказ номер", "номер продажи",
                            "документ продажи", "чек no"],
    ("sales", "currency"): ["currency", "валюта"],
    ("money", "currency"): ["currency", "валюта"],
}

_ALIAS_RE = re.compile(r"[^0-9a-zа-яё]+")


def norm_header(s: object) -> str:
    """Нормализация заголовка: нижний регистр, ё->е, без знаков препинания, пробелы схлопнуты."""
    t = str(s if s is not None else "").casefold().replace("ё", "е")
    return _ALIAS_RE.sub(" ", t).strip()


SYNONYMS: dict[tuple[str, str], set[str]] = {k: {norm_header(x) for x in v} for k, v in _RAW.items()}
ALL_KNOWN_HEADERS: set[str] = set().union(*SYNONYMS.values())

IN_VALUES = {"in", "income", "inflow", "приход", "поступление", "доход", "входящий", "входящая", "+", "пополнение",
             "receipt", "debit", "поступил", "приходный", "приход средств", "оплата от клиента"}
OUT_VALUES = {"out", "expense", "outflow", "расход", "списание", "исходящий", "исходящая", "-", "выплата",
              "расходный", "расход средств", "платеж", "платёж", "затраты", "credit", "оплата поставщику"}
IN_NORM = {n for n in map(norm_header, IN_VALUES) if n} | {"+"}
OUT_NORM = {n for n in map(norm_header, OUT_VALUES) if n} | {"-", "−"}

EMPTY_TOKENS = {"", "-", "—", "–", "−", "n/a", "na", "n a", "null", "none", "nan", "нет", "н/д", "нд", "#n/a", "#н/д",
                "#value!", "#ref!", "#div/0!", "#name?", "#num!", "#null!", "#знач!", "#дел/0!", "#имя?", "#ссылка!",
                "(пусто)", "пусто", "не указан", "не указано", "--"}

TOTAL_RE = re.compile(r"^\s*(итого|итог|всего|total|grand total|subtotal|промежуточный итог)\b", re.IGNORECASE)
