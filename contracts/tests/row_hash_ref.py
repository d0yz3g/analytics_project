"""Эталонная реализация ключа строки row_hash (правило R11, контракты v1.1).
importer (Ч6) и миграции обязаны давать тот же хеш на векторах tests/row_hash_vectors.json."""
import hashlib
import re
from decimal import Decimal, ROUND_HALF_UP

SEP = '\x1f'
SALE_FIELDS = ['date', 'product', 'quantity', 'amount', 'customer', 'channel', 'unit_cost', 'order_id']
MONEY_FIELDS = ['date', 'amount', 'direction', 'category', 'counterparty']
DIGITS = {'quantity': 3, 'amount': 2, 'unit_cost': 2}


def norm_text(s):
    return re.sub(r'\s+', ' ', str(s).strip()).casefold()


def norm_num(x, digits):
    q = Decimal(str(x)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    if q == 0:
        q = abs(q)  # «-0.00» → «0.00»
    return f'{q:.{digits}f}'


def _norm(field, value):
    if value is None or value == '':
        return ''
    if field == 'date':
        return str(value)
    if field in DIGITS:
        return norm_num(value, DIGITS[field])
    return norm_text(value)


def row_hash(row, kind):
    fields = SALE_FIELDS if kind == 'sales' else MONEY_FIELDS
    payload = SEP.join(_norm(f, row.get(f)) for f in fields)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def dup_indices(rows, kind):
    """dup_idx: номер (с 0) строки с тем же row_hash внутри файла."""
    seen, out = {}, []
    for r in rows:
        h = row_hash(r, kind)
        out.append((h, seen.get(h, 0)))
        seen[h] = seen.get(h, 0) + 1
    return out
