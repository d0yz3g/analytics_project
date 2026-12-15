"""Проверка адаптера Online Retail II на маленьком образце с теми же столбцами, что в оригинале."""
import importlib.util
from pathlib import Path

import pandas as pd

from synthgen.validate import Schemas, check_rows, default_contracts

spec = importlib.util.spec_from_file_location(
    "adapt", Path(__file__).resolve().parents[2] / "open" / "adapt_online_retail_ii.py")
adapt_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapt_mod)

SAMPLE = pd.DataFrame({
    "Invoice": ["489434", "489434", "C489449", "489450", "489451", "489452", "489453"],
    "StockCode": ["85048", "79323P", "22087", "POST", "21232", "21871", "TEST001"],
    "Description": ["15CM CHRISTMAS GLASS BALL 20 LIGHTS", " PINK CHERRY LIGHTS ", "PAPER BUNTING WHITE LACE",
                    "POSTAGE", None, "SAVE THE PLANET MUG", "This is a test product."],
    "Quantity": [12, 12, -12, 1, 5, 6, 1],
    "InvoiceDate": pd.to_datetime(["2009-12-01 07:45", "2009-12-01 07:45", "2009-12-01 10:33",
                                   "2009-12-01 11:00", "2009-12-01 11:10", "2009-12-01 12:00", "2009-12-01 12:30"]),
    "Price": [6.95, 6.75, 2.95, 18.0, 1.25, 0.0, 4.5],
    "Customer ID": [13085.0, 13085.0, 16321.0, 12345.0, None, 12682.0, 12346.0],
    "Country": ["United Kingdom", "United Kingdom", "Australia", "Germany", "United Kingdom", "France", "UK"],
})


def test_adapter_produces_contract_rows():
    rows, st = adapt_mod.adapt(SAMPLE)
    assert check_rows(Schemas(default_contracts()), rows, "sales") == []
    assert st == {"service_code": 2, "empty_description": 1, "non_positive_price": 1,
                  "rows_total": 7, "rows_loaded": 3, "returns": 1}
    assert rows.loc[1, "product"] == "PINK CHERRY LIGHTS"
    assert rows.loc[2, "amount"] == -35.4 and rows.loc[2, "channel"] == "Экспорт"
    assert rows.loc[0, "customer"] == "Клиент 13085"
    assert rows["order_id"].tolist() == ["489434", "489434", "C489449"]
