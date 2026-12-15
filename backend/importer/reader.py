"""Чтение файла в «сырую» таблицу: кодировка, разделитель, лист xlsx, строка заголовка.

Файл обрабатывается в памяти и нигде не сохраняется (решение 2026-11-03).
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from typing import Any

from .models import ImporterError
from .parsing import is_blank
from .vocab import ALL_KNOWN_HEADERS, norm_header

MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 400 * 1024 * 1024  # защита от «бомбы» в xlsx
MAX_ROWS = 1_000_000
HEADER_SCAN_ROWS = 30
EMPTY_ROWS_STOP = 2000  # xlsx с «размеченными» пустыми строками до миллиона
SNIFF_LINES = 100

CSV_EXT = {".csv", ".txt", ".tsv"}
XLSX_EXT = {".xlsx", ".xlsm"}
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


@dataclass
class RawTable:
    header: list[str]
    rows: list[list[Any]]  # исходные значения ячеек после заголовка, без полностью пустых строк
    row_numbers: list[int]  # номер строки в файле (для csv номер физической строки), с 1
    fmt: str
    encoding: str | None = None
    delimiter: str | None = None
    sheet: str | None = None
    sheets: list[str] = field(default_factory=list)
    header_row: int = 1
    blank_rows: int = 0
    notes: list[str] = field(default_factory=list)  # информационные пометки на русском


# ---------------------------------------------------------------- кодировка

def _cyr_score(text: str) -> float:
    """Правдоподобность русского текста: доля строчных кириллических букв и отсутствие мусора."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    cyr = [c for c in letters if "Ѐ" <= c <= "ӿ"]
    low = sum(1 for c in cyr if c.islower())
    junk = sum(1 for c in text if "─" <= c <= "▟" or c in "�")  # рамки cp866, замены
    mixed = len(re.findall(r"[а-яё][А-ЯЁ][а-яё]", text))  # «пРиВеТ»: признак чужой кодовой страницы
    return (low / max(len(cyr), 1)) * (len(cyr) / len(letters)) - (junk + mixed) / max(len(text), 1) * 5


def decode_bytes(data: bytes) -> tuple[str, str]:
    """Возвращает (текст, имя кодировки). Бросает ImporterError, если это не текст."""
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:].decode("utf-8"), "utf-8-sig"
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16"), "utf-16"
    sample = data[:4096]
    if b"\x00" in sample:
        even = sample[0::2].count(0)
        odd = sample[1::2].count(0)
        if odd > even * 3 and odd > 20:
            return data.decode("utf-16-le", errors="strict"), "utf-16-le"
        if even > odd * 3 and even > 20:
            return data.decode("utf-16-be", errors="strict"), "utf-16-be"
        raise ImporterError("not_text", "Файл не похож на таблицу: внутри двоичные данные. "
                                        "Сохраните данные как Excel (.xlsx) или CSV и загрузите снова.")
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    best: tuple[float, str, str] | None = None
    for enc in ("cp1251", "cp866", "koi8-r"):
        try:
            text = data.decode(enc)
        except UnicodeDecodeError:
            continue
        sc = _cyr_score(text[:20000])
        if best is None or sc > best[0]:
            best = (sc, enc, text)
    if best is None or best[0] < 0.2:
        try:
            return data.decode("cp1252"), "cp1252"
        except UnicodeDecodeError:
            raise ImporterError("bad_encoding", "Не удалось определить кодировку файла. "
                                                "Сохраните его как CSV в кодировке UTF-8 или как .xlsx.")
    return best[2], best[1]


# ---------------------------------------------------------------- csv

def detect_delimiter(text: str) -> str:
    lines = [ln for ln in text.splitlines()[:SNIFF_LINES] if ln.strip() and not ln.lower().startswith("sep=")]
    best, best_score = ";", -1.0
    for d in (";", ",", "\t", "|"):
        try:
            recs = list(csv.reader(lines, delimiter=d))
        except csv.Error:
            continue
        counts = [len(r) for r in recs if r]
        if not counts:
            continue
        modal = max(set(counts), key=counts.count)
        if modal < 2:
            continue
        consistency = counts.count(modal) / len(counts)
        score = consistency * 10 + min(modal, 15) * 0.1
        if score > best_score:
            best, best_score = d, score
    return best


def _read_csv(data: bytes) -> tuple[list[list[Any]], list[int], str, str]:
    text, enc = decode_bytes(data)
    delim = None
    m = re.match(r"\s*sep=(.)\s*\r?\n", text, re.I)
    if m:
        delim = m.group(1)
        text = text[m.end():]
    if delim is None:
        delim = detect_delimiter(text)
    rows: list[list[Any]] = []
    nums: list[int] = []
    csv.field_size_limit(1_000_000)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delim, quotechar='"')
    try:
        for rec in reader:
            rows.append(rec)
            nums.append(reader.line_num)
            if len(rows) > MAX_ROWS:
                raise ImporterError("too_many_rows", f"В файле больше {MAX_ROWS:,} строк. Разделите его на части.".replace(",", " "))
    except csv.Error as e:
        raise ImporterError("bad_csv", f"Файл не удалось разобрать как CSV (ошибка около строки {reader.line_num}): "
                                       "проверьте кавычки в тексте. Либо сохраните данные как .xlsx.") from e
    return rows, nums, enc, delim


# ---------------------------------------------------------------- xlsx

def _check_zip(data: bytes) -> None:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise ImporterError("bad_xlsx", "Файл Excel повреждён или не является .xlsx. "
                                        "Откройте его в Excel и сохраните заново как «Книга Excel (.xlsx)».") from e
    infos = zf.infolist()
    if len(infos) > 5000 or sum(i.file_size for i in infos) > MAX_UNCOMPRESSED_BYTES:
        raise ImporterError("xlsx_too_big", "Файл Excel слишком большой после распаковки. Разделите данные на несколько файлов.")
    if any(i.filename.lower().endswith("vbaproject.bin") for i in infos):
        pass  # макросы не выполняются, openpyxl их не запускает


def _iter_sheet(ws, limit: int | None = None):
    empty_streak = 0
    n = 0
    for idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
        if all(is_blank(c) for c in row):
            empty_streak += 1
            if empty_streak >= EMPTY_ROWS_STOP:
                return
            yield idx, None
        else:
            empty_streak = 0
            yield idx, list(row)
        n += 1
        if limit and n >= limit:
            return


def _read_xlsx(data: bytes, sheet: str | None):
    _check_zip(data)
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:  # openpyxl бросает разные типы на битых файлах
        raise ImporterError("bad_xlsx", "Не удалось открыть файл Excel: он повреждён, защищён паролем или имеет неподдерживаемый вид. "
                                        "Сохраните его заново как .xlsx без пароля.") from e
    try:
        visible = [ws for ws in wb.worksheets if getattr(ws, "sheet_state", "visible") == "visible"] or list(wb.worksheets)
        names = [ws.title for ws in visible]
        if not visible:
            raise ImporterError("empty_file", "В файле Excel нет листов с данными.")
        if sheet is not None:
            chosen = next((ws for ws in visible if ws.title == sheet), None)
            if chosen is None:
                raise ImporterError("no_sheet", f"В файле нет листа «{sheet}». Есть листы: {', '.join(names)}.")
        elif len(visible) == 1:
            chosen = visible[0]
        else:
            best = (-1.0, visible[0])
            for ws in visible:
                head = [r for _, r in _iter_sheet(ws, 200) if r]
                hs = max((_header_score(r) for r in head[:HEADER_SCAN_ROWS]), default=0)
                sc = hs * 100 + len(head)
                if sc > best[0]:
                    best = (sc, ws)
            chosen = best[1]
        rows, nums = [], []
        for idx, r in _iter_sheet(chosen):
            rows.append(r if r is not None else [])
            nums.append(idx)
            if len(rows) > MAX_ROWS:
                raise ImporterError("too_many_rows", f"В листе больше {MAX_ROWS:,} строк. Разделите файл на части.".replace(",", " "))
        return rows, nums, chosen.title, names
    finally:
        wb.close()


# ---------------------------------------------------------------- заголовок и сборка таблицы

def _header_score(row: list[Any]) -> int:
    return sum(1 for c in row if isinstance(c, str) and norm_header(c) in ALL_KNOWN_HEADERS)


def _looks_like_header(row: list[Any], nxt: list[Any] | None) -> bool:
    cells = [c for c in row if not is_blank(c)]
    if len(cells) < 2:
        return False
    texty = sum(1 for c in cells if isinstance(c, str) and not re.fullmatch(r"[\d\s.,:/\-+()]+", c))
    return texty >= max(2, int(0.7 * len(cells))) and nxt is not None


def find_header_index(rows: list[list[Any]]) -> int:
    """Индекс строки заголовка среди первых строк: по числу узнаваемых названий, иначе по виду."""
    scan = [(i, r) for i, r in enumerate(rows[:HEADER_SCAN_ROWS]) if r and any(not is_blank(c) for c in r)]
    if not scan:
        raise ImporterError("empty_file", "Файл пустой: в нём нет ни одной строки с данными.")
    best_i, best = max(scan, key=lambda t: (_header_score(t[1]), -t[0]))
    if _header_score(best) >= 2:
        return best_i
    for k, (i, r) in enumerate(scan):
        nxt = scan[k + 1][1] if k + 1 < len(scan) else None
        if _looks_like_header(r, nxt):
            return i
    return scan[0][0]


def _unique_headers(cells: list[Any], width: int) -> list[str]:
    out: list[str] = []
    seen: dict[str, int] = {}
    for j in range(width):
        c = cells[j] if j < len(cells) else None
        name = " ".join(str(c).split()) if not is_blank(c) else f"Столбец {j + 1}"
        key = name.casefold()
        seen[key] = seen.get(key, 0) + 1
        out.append(name if seen[key] == 1 else f"{name} ({seen[key]})")
    return out


def read_table(data: bytes, filename: str, sheet: str | None = None, header_row: int | None = None) -> RawTable:
    """Читает csv/xlsx из байтов. Все проблемы чтения превращаются в ImporterError с русским текстом."""
    if not data:
        raise ImporterError("empty_file", "Файл пустой (0 байт).")
    if len(data) > MAX_FILE_BYTES:
        raise ImporterError("file_too_big", f"Файл больше {MAX_FILE_BYTES // (1024 * 1024)} МБ. Разделите данные на несколько файлов.")
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    notes: list[str] = []
    if data[:8] == _OLE:
        raise ImporterError("xls_unsupported", "Старый формат Excel (.xls) не поддерживается. "
                                               "Откройте файл в Excel и сохраните как «Книга Excel (.xlsx)» или как CSV.")
    is_zip = data[:2] == b"PK"
    if ext in (".ods", ".numbers", ".pdf", ".docx", ".json", ".xml"):
        raise ImporterError("format_unsupported", f"Формат «{ext}» не поддерживается. Загрузите файл .xlsx или .csv.")
    fmt = "xlsx" if (is_zip or ext in XLSX_EXT) else "csv"
    if ext in XLSX_EXT and not is_zip:
        raise ImporterError("bad_xlsx", "Файл с расширением .xlsx не является книгой Excel. Откройте его в Excel и сохраните заново.")
    if ext in CSV_EXT and is_zip:
        notes.append("Файл с расширением CSV на самом деле оказался книгой Excel; прочитан как Excel.")
    enc = delim = sheet_name = None
    sheets: list[str] = []
    if fmt == "xlsx":
        rows, nums, sheet_name, sheets = _read_xlsx(data, sheet)
        if len(sheets) > 1 and sheet is None:
            notes.append(f"В файле несколько листов ({', '.join(sheets)}); использован лист «{sheet_name}».")
    else:
        rows, nums, enc, delim = _read_csv(data)
    if header_row is not None:
        try:
            hi = nums.index(header_row)
        except ValueError:
            raise ImporterError("bad_header_row", f"Строки {header_row} нет в файле.")
    else:
        hi = find_header_index(rows)
    width = max((len(r) for r in rows[hi:hi + 200]), default=0)
    hdr_cells = rows[hi]
    # отбрасываем хвост полностью пустых столбцов
    body_rows = rows[hi + 1:]
    body_nums = nums[hi + 1:]
    while width > 0 and is_blank(hdr_cells[width - 1] if width - 1 < len(hdr_cells) else None) and \
            all(is_blank(r[width - 1] if width - 1 < len(r) else None) for r in body_rows[:5000]):
        width -= 1
    if width == 0:
        raise ImporterError("empty_file", "В файле нет таблицы с данными.")
    header = _unique_headers(hdr_cells, width)
    out_rows, out_nums, blank = [], [], 0
    for r, n in zip(body_rows, body_nums):
        if not r or all(is_blank(c) for c in r):
            blank += 1
            continue
        rr = list(r[:width]) + [None] * (width - len(r))
        out_rows.append(rr)
        out_nums.append(n)
    # empty_streak обрезал хвост xlsx: пустые строки в нём не считаем
    if not out_rows:
        raise ImporterError("no_data_rows", "В файле есть заголовки, но нет ни одной строки данных.")
    return RawTable(header=header, rows=out_rows, row_numbers=out_nums, fmt=fmt, encoding=enc, delimiter=delim,
                    sheet=sheet_name, sheets=sheets, header_row=nums[hi], blank_rows=blank, notes=notes)
