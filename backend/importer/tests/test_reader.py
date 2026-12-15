import datetime as dt
import io

import openpyxl
import pytest

from backend.importer import reader
from backend.importer.models import ImporterError
from backend.importer.reader import decode_bytes, detect_delimiter, read_table
from . import fixtures as fx

TEXT = "Дата;Товар;Количество;Сумма\n05.01.2024;Латте большой;2;1 234,50\n06.01.2024;Чёрный чай;1;600,00\n"


@pytest.mark.parametrize("enc", ["utf-8", "utf-8-sig", "cp1251", "cp866", "koi8-r", "utf-16"])
def test_encodings(enc):
    text, name = decode_bytes(TEXT.encode(enc))
    assert text.lstrip("﻿") == TEXT
    if enc in ("utf-8", "utf-8-sig", "utf-16"):
        assert name == enc


@pytest.mark.parametrize("enc", ["cp1251", "cp866", "utf-8", "utf-8-sig"])
@pytest.mark.parametrize("delim", [";", ",", "\t", "|"])
def test_csv_matrix(enc, delim):
    rows = fx.sales_rows(40)
    data = fx.to_csv_bytes(fx.RU_SALES, [[r["date"].strftime("%d.%m.%Y"), r["product"], r["quantity"], fx.fmt_num(r["amount"], ",") if delim != "," else r["amount"],
                                          r["customer"] or "", r["channel"], r["unit_cost"]] for r in rows], delimiter=delim, encoding=enc)
    t = read_table(data, "a.csv")
    assert t.header == fx.RU_SALES
    assert len(t.rows) == 40
    assert t.delimiter == delim


def test_delimiter_not_fooled_by_decimal_comma():
    text = "Дата;Сумма;Тип\n05.01.2024;1 234,50;Приход\n06.01.2024;99,9;Расход\n"
    assert detect_delimiter(text) == ";"


def test_quoted_fields_and_multiline():
    data = 'Дата,Товар,Сумма\n2024-01-05,"Кофе, большой",100\n2024-01-06,"Торт ""Наполеон""",200\n2024-01-07,"Строка\nс переносом",300\n'.encode()
    t = read_table(data, "a.csv")
    assert [r[1] for r in t.rows] == ["Кофе, большой", 'Торт "Наполеон"', "Строка\nс переносом"]


def test_excel_sep_hint_line():
    t = read_table("sep=;\nДата;Сумма\n05.01.2024;100\n".encode("utf-8-sig"), "a.csv")
    assert t.header == ["Дата", "Сумма"] and t.delimiter == ";"


def test_title_rows_above_header_csv_and_xlsx():
    data = "Отчёт за январь\n\nДата;Товар;Количество;Сумма\n05.01.2024;Латте;2;100\n".encode()
    t = read_table(data, "a.csv")
    assert t.header == ["Дата", "Товар", "Количество", "Сумма"] and t.header_row == 3 and t.row_numbers == [4]
    x = fx.sales_ru_xlsx(fx.sales_rows(5), title_rows=3)
    t = read_table(x, "a.xlsx")
    assert t.header == fx.RU_SALES and len(t.rows) == 5 and t.header_row == 4


def test_blank_rows_and_columns_skipped():
    data = "Дата;Товар;Сумма;;\n05.01.2024;Латте;100;;\n;;;;\n   ;;;;\n06.01.2024;Чай;50;;\n".encode()
    t = read_table(data, "a.csv")
    assert t.header == ["Дата", "Товар", "Сумма"] and len(t.rows) == 2 and t.blank_rows == 2


def test_duplicate_and_empty_headers_made_unique():
    t = read_table("Сумма;Сумма;;Товар\n1;2;3;4\n".encode(), "a.csv")
    assert t.header == ["Сумма", "Сумма (2)", "Столбец 3", "Товар"]


def test_xlsx_multi_sheet_picks_data_sheet_and_dates_are_datetimes():
    rows = fx.sales_rows(10)
    wb = fx.to_xlsx_bytes({"Инструкция": [["Как пользоваться"], ["Заполните лист Продажи"]],
                           "Продажи": [fx.RU_SALES] + [[dt.datetime.combine(r["date"], dt.time()), r["product"], r["quantity"], r["amount"], r["customer"], r["channel"], r["unit_cost"]] for r in rows]})
    t = read_table(wb, "a.xlsx")
    assert t.sheet == "Продажи" and t.sheets == ["Инструкция", "Продажи"]
    assert isinstance(t.rows[0][0], dt.datetime)
    assert any("несколько листов" in n for n in t.notes)
    t2 = read_table(wb, "a.xlsx", sheet="Инструкция", header_row=1)
    assert t2.sheet == "Инструкция"
    with pytest.raises(ImporterError) as e:
        read_table(wb, "a.xlsx", sheet="Нет такого")
    assert "Нет такого" in e.value.message_ru


def test_hidden_sheet_ignored():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Продажи"
    ws.append(fx.RU_SALES)
    ws.append([dt.datetime(2024, 1, 5), "Латте", 1, 100, None, None, None])
    h = wb.create_sheet("Скрытый")
    h.sheet_state = "hidden"
    h.append(["a", "b"])
    out = io.BytesIO()
    wb.save(out)
    t = read_table(out.getvalue(), "a.xlsx")
    assert t.sheets == ["Продажи"]


def test_xlsx_trailing_formatted_empty_rows_do_not_hang():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Дата", "Сумма"])
    ws.append([dt.datetime(2024, 1, 5), 100])
    ws["A200000"].number_format = "0.00"
    ws["B200000"] = None
    out = io.BytesIO()
    wb.save(out)
    t = read_table(out.getvalue(), "a.xlsx")
    assert len(t.rows) == 1


@pytest.mark.parametrize("data,name,code", [
    (b"", "a.csv", "empty_file"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 100, "a.xls", "xls_unsupported"),
    (b"PK\x03\x04garbage", "a.xlsx", "bad_xlsx"),
    (b"not a zip", "a.xlsx", "bad_xlsx"),
    (b"%PDF-1.4 ...", "a.pdf", "format_unsupported"),
    (bytes(range(256)) * 20, "a.csv", "not_text"),
    ("Дата;Сумма\n".encode(), "a.csv", "no_data_rows"),
    (b"\n\n\n", "a.csv", "empty_file"),
])
def test_fatal_files_have_russian_message(data, name, code):
    with pytest.raises(ImporterError) as e:
        read_table(data, name)
    assert e.value.code == code
    assert any("а" <= ch <= "я" for ch in e.value.message_ru.lower())


def test_xlsx_named_csv_is_read_as_excel():
    t = read_table(fx.sales_ru_xlsx(fx.sales_rows(3)), "export.csv")
    assert t.fmt == "xlsx" and any("на самом деле" in n for n in t.notes)


def test_zip_bomb_guard(monkeypatch):
    monkeypatch.setattr(reader, "MAX_UNCOMPRESSED_BYTES", 1000)
    with pytest.raises(ImporterError) as e:
        read_table(fx.sales_ru_xlsx(fx.sales_rows(50)), "a.xlsx")
    assert e.value.code == "xlsx_too_big"


def test_too_big_file(monkeypatch):
    monkeypatch.setattr(reader, "MAX_FILE_BYTES", 10)
    with pytest.raises(ImporterError) as e:
        read_table(b"a;b\n1;2\n3;4\n", "a.csv")
    assert e.value.code == "file_too_big"
