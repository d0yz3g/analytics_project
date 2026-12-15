/**
 * Имитация модуля importer: предпросмотр файла (UploadPreview), применение ColumnMapping по R21
 * и проверки строк с кодами проблем из реестра (enums.json). CSV разбирается по-настоящему;
 * для .xlsx мок возвращает типовой лист [допущение: Excel разбирает бэкенд].
 * Результат — помесячные агрегаты (исходный файл не хранится) и UploadReport.
 */
import type { ColumnMapping, Currency, UploadKind, UploadPreview, UploadReport } from '../contracts/generated';
import { COST_CLASS_LABELS } from '../contracts/labels';
import { emptySalesMonth, type DataPart, type MoneyLine } from './model';
import { addMonths, r2, ruNum } from './util';

type Issue = UploadReport['issues'][number];
type Mapping = ColumnMapping['mapping'];

export class ImportError extends Error {
  constructor(
    readonly code: 'unsupported_file_type' | 'file_too_large' | 'file_unreadable' | 'mapping_invalid' | 'validation_error',
    message: string,
    readonly field?: string,
  ) {
    super(message);
  }
}

const CANNED: Record<UploadKind, { columns: string[]; rows: string[][] }> = {
  sales: {
    columns: ['Дата', 'Номенклатура', 'Кол-во', 'Цена', 'Покупатель', 'Точка продаж', 'Себестоимость', '№ чека'],
    rows: [
      ['01.10.2026', 'Кофе в зёрнах 1 кг', '2', '7 900', 'Клиент 0142', 'Офлайн-точка «Центр»', '4 610', 'Ч-10001'],
      ['01.10.2026', 'Чай листовой 250 г', '1', '3 200', '', 'Маркетплейс', '1 750', 'Ч-10002'],
      ['02.10.2026', 'Кофемолка ручная', '1', '12 900', 'Клиент 0077', 'Сайт', '7 400', 'Ч-10003'],
      ['02.10.2026', 'Кофе в зёрнах 1 кг', '-1', '7 900', 'Клиент 0142', 'Офлайн-точка «Центр»', '4 610', 'Ч-10004'],
      ['03.10.2026', 'Сироп ванильный', '3', '1 800', '', 'Офлайн-точка «Север»', '970', 'Ч-10005'],
      ['04.10.2026', 'Кофе в зёрнах 1 кг', '1', '7 900', 'Клиент 0311', 'Сайт', '4 610', 'Ч-10006'],
    ],
  },
  money: {
    columns: ['Дата операции', 'Приход', 'Расход', 'Назначение', 'Контрагент'],
    rows: [
      ['01.10.2026', '', '1 150 000', 'Аренда', 'ИП «Арендодатель»'],
      ['02.10.2026', '', '2 400 000', 'Закупка товара', 'Поставщик «Альфа»'],
      ['03.10.2026', '386 400', '', 'Выручка эквайринг', 'Банк'],
      ['05.10.2026', '', '318 000', 'Логистика', 'Транспортная компания'],
      ['05.10.2026', '1 200', '980', 'Связь', 'Оператор'],
      ['07.10.2026', '410 250', '', 'Выручка эквайринг', 'Банк'],
    ],
  },
};

/** Синонимы столбцов для подсказки сопоставления. */
const SYNONYMS: Record<string, string[]> = {
  date: ['дата', 'date', 'день'],
  product: ['товар', 'product', 'наименование', 'номенклатура', 'услуга'],
  quantity: ['количество', 'кол-во', 'qty', 'quantity', 'шт'],
  amount: ['сумма', 'amount', 'выручка', 'итого', 'стоимость'],
  unit_price: ['цена', 'price', 'price_unit'],
  customer: ['клиент', 'покупатель', 'customer'],
  channel: ['канал', 'channel', 'точка', 'магазин', 'источник'],
  unit_cost: ['себестоимость', 'unit_cost', 'закупочная', 'себест'],
  order_id: ['чек', 'заказ', 'order'],
  currency: ['валюта', 'currency'],
  direction: ['направление', 'тип', 'direction', 'приход/расход', 'вид операции'],
  amount_in: ['приход', 'поступление', 'кредит', 'in'],
  amount_out: ['расход', 'списание', 'дебет', 'out'],
  category: ['статья', 'категория', 'category', 'назначение'],
  counterparty: ['контрагент', 'counterparty', 'получатель', 'плательщик'],
};

function detectDelimiter(line: string): string {
  return [';', ',', '\t'].map((d) => [d, line.split(d).length] as const).sort((a, b) => b[1] - a[1])[0][0];
}

/** Разбор CSV с кавычками; пустые строки отбрасываются (их число — для blank_rows). */
export function parseCsv(text: string): { rows: string[][]; blank: number } {
  const clean = text.replace(/^﻿/, '');
  const d = detectDelimiter(clean.split(/\r?\n/)[0] ?? '');
  const rows: string[][] = [];
  let blank = 0;
  let row: string[] = [];
  let cell = '';
  let quoted = false;
  const endRow = () => {
    row.push(cell.trim());
    if (row.some((c) => c !== '')) rows.push(row);
    else blank++;
    row = [];
    cell = '';
  };
  for (let i = 0; i < clean.length; i++) {
    const ch = clean[i];
    if (quoted) {
      if (ch === '"' && clean[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === d) {
      row.push(cell.trim());
      cell = '';
    } else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && clean[i + 1] === '\n') i++;
      endRow();
    } else cell += ch;
  }
  if (cell || row.length) endRow();
  return { rows, blank: Math.max(0, blank - 1) };
}

export interface ParsedFile {
  sheets: string[];
  sheet: string | null;
  columns: string[];
  rows: string[][];
  blank: number;
}

export async function readFile(file: File, kind: UploadKind | undefined, sheet?: string, headerRow?: number): Promise<ParsedFile> {
  if (!/\.(csv|xlsx)$/i.test(file.name)) throw new ImportError('unsupported_file_type', 'Поддерживаются только файлы .xlsx и .csv.', 'file');
  if (file.size > 20 * 1024 * 1024) throw new ImportError('file_too_large', 'Файл больше 20 МБ. Разделите его на части.', 'file');
  if (/\.xlsx$/i.test(file.name)) {
    const k = kind ?? 'sales';
    const sheets = k === 'sales' ? ['Продажи', 'Справочник'] : ['Выписка'];
    const chosen = sheet && sheets.includes(sheet) ? sheet : sheets[0];
    if (chosen === 'Справочник') return { sheets, sheet: chosen, columns: ['Код', 'Наименование', 'Группа'], rows: [['001', 'Кофе в зёрнах 1 кг', 'Кофе'], ['002', 'Чай листовой 250 г', 'Чай']], blank: 0 };
    const c = CANNED[k];
    // Типовой лист: строки примера повторены на три месяца.
    const rows: string[][] = [];
    for (let m = 0; m < 3; m++)
      for (let rep = 0; rep < 8; rep++)
        for (const r of c.rows) rows.push(r.map((v, j) => (j === 0 ? shiftDate(v, -m, rep) : j === c.columns.length - 1 && k === 'sales' ? `${v}-${m}${rep}` : v)));
    return { sheets, sheet: chosen, columns: c.columns, rows, blank: 0 };
  }
  let text: string;
  try {
    text = await file.text();
  } catch {
    throw new ImportError('file_unreadable', 'Не удалось прочитать файл.', 'file');
  }
  const { rows, blank } = parseCsv(text);
  const skip = headerRow ? headerRow - 1 : 0;
  const body = rows.slice(skip);
  if (body.length < 1 || body[0].length < 2) throw new ImportError('file_unreadable', 'Не удалось найти столбцы: в файле меньше двух столбцов или нет строк.', 'file');
  return { sheets: [], sheet: null, columns: body[0].map((c, i) => c || `Столбец ${i + 1}`), rows: body.slice(1), blank };
}

function shiftDate(v: string, months: number, day: number): string {
  const m = v.match(/^(\d{2})\.(\d{2})\.(\d{4})$/);
  if (!m) return v;
  const p = addMonths(`${m[3]}-${m[2]}`, months);
  return `${String(Math.min(28, Number(m[1]) + day * 3)).padStart(2, '0')}.${p.slice(5, 7)}.${p.slice(0, 4)}`;
}

export function suggestMapping(kind: UploadKind, columns: string[]): ColumnMapping {
  const fields =
    kind === 'sales'
      ? ['date', 'product', 'quantity', 'amount', 'unit_price', 'customer', 'channel', 'unit_cost', 'order_id', 'currency']
      : ['date', 'amount_in', 'amount_out', 'direction', 'amount', 'category', 'counterparty', 'currency'];
  const mapping: Record<string, string> = {};
  const used = new Set<string>();
  for (const f of fields) {
    const hit = columns.find((c) => !used.has(c) && SYNONYMS[f].some((s) => c.toLowerCase().includes(s)));
    if (hit) {
      mapping[f] = hit;
      used.add(hit);
    }
  }
  if (kind === 'money') {
    // Ровно один способ направления (R21).
    if (mapping.amount_in && mapping.amount_out) {
      delete mapping.amount;
      delete mapping.direction;
    } else {
      delete mapping.amount_in;
      delete mapping.amount_out;
    }
  }
  if (kind === 'sales' && mapping.amount && mapping.unit_price) delete mapping.unit_price;
  return { kind, mapping: mapping as Mapping };
}

export function buildPreview(f: ParsedFile, kind: UploadKind | undefined): UploadPreview {
  const suggested = kind ? suggestMapping(kind, f.columns) : null;
  return {
    sheets: f.sheets,
    sheet: f.sheet,
    columns: f.columns,
    sample_rows: f.rows.slice(0, 10).map((r) => f.columns.map((_, j) => (r[j] === undefined || r[j] === '' ? null : r[j]))),
    rows_estimate: f.rows.length,
    suggested_mapping: suggested,
  };
}

// ---------- Проверка сопоставления (R21) ----------

export function checkMapping(m: ColumnMapping, columns: string[]): string | null {
  const map = m.mapping as Record<string, string>;
  for (const [field, col] of Object.entries(map)) if (!columns.includes(col)) return `Столбца «${col}» (поле ${field}) нет в файле.`;
  const cols = Object.values(map);
  if (new Set(cols).size !== cols.length) return 'Один столбец файла сопоставлен с несколькими полями.';
  if (!map.date) return 'Не выбран столбец с датой.';
  if (m.kind === 'sales') {
    if (!map.product) return 'Не выбран столбец с товаром или услугой.';
    if (!map.amount && !map.unit_price) return 'Выберите столбец с суммой строки или с ценой за единицу.';
    return null;
  }
  const ways = [!!(map.amount && map.direction), !!(map.amount_in || map.amount_out), !!(map.amount && m.direction_from_sign)].filter(Boolean).length;
  if (map.amount_in && !map.amount_out) return 'Для двух столбцов «Приход/Расход» выберите оба столбца.';
  if (!map.amount_in && map.amount_out) return 'Для двух столбцов «Приход/Расход» выберите оба столбца.';
  if (ways !== 1) return 'Выберите ровно один способ определить направление: столбец направления, два столбца «Приход/Расход» или знак суммы.';
  if (map.direction && !m.direction_values) return 'Укажите, какие значения столбца направления означают приход и расход.';
  return null;
}

// ---------- Разбор строк ----------

function parseDate(v: string, fmt?: string): string | null {
  const s = v.trim();
  let y: number, mo: number, d: number;
  let m: RegExpMatchArray | null;
  if ((!fmt || fmt === '%Y-%m-%d') && (m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})/))) [y, mo, d] = [+m[1], +m[2], +m[3]];
  else if ((!fmt || fmt.startsWith('%d')) && (m = s.match(/^(\d{1,2})[./](\d{1,2})[./](\d{4})$/))) [d, mo, y] = [+m[1], +m[2], +m[3]];
  else if (fmt?.startsWith('%m') && (m = s.match(/^(\d{1,2})[./](\d{1,2})[./](\d{4})$/))) [mo, d, y] = [+m[1], +m[2], +m[3]];
  else return null;
  if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
  return `${y}-${String(mo).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
}

function parseNum(v: string | undefined, sep?: '.' | ','): number | null {
  if (v === undefined) return null;
  let s = v.replace(/[\s  ₸₽$€]/g, '').replace('−', '-');
  if (!s) return null;
  if (sep === ',' || (!sep && /,\d{1,2}$/.test(s))) s = s.replace(/\./g, '').replace(',', '.');
  else s = s.replace(/,/g, '');
  const n = Number(s);
  return Number.isFinite(n) ? n : NaN;
}

const TODAY = '2026-12-31';

export interface ImportResult {
  part: DataPart;
  report: Omit<UploadReport, 'upload_id' | 'filename' | 'status' | 'created_at' | 'finished_at' | 'column_mapping' | 'error_message_ru'> & { status: 'done' | 'failed'; error_message_ru: string | null };
  /** Ключи строк для duplicate_existing [упрощение моков: не sha256 R11]. */
  keys: string[];
}

export function applyMapping(
  f: ParsedFile,
  m: ColumnMapping,
  ctx: { currency: Currency; existingKeys: Set<string>; classOf: (dir: 'in' | 'out', category: string) => { cls: string; mapped: boolean } },
): ImportResult {
  const map = m.mapping as Record<string, string>;
  const col = (field: string) => (map[field] ? f.columns.indexOf(map[field]) : -1);
  const cell = (r: string[], field: string) => {
    const j = col(field);
    return j < 0 ? undefined : (r[j] ?? '').trim();
  };
  const issues = new Map<string, Issue>();
  const add = (code: string, severity: Issue['severity'], column: string | null, row: number, message: (n: number) => string, rowCount = true) => {
    const key = `${code}|${column ?? ''}`;
    const it = issues.get(key) ?? { code: code as Issue['code'], severity, column, count: 0, example_rows: [], message_ru: '' };
    it.count += 1;
    if (rowCount && it.example_rows.length < 5 && row > 0) it.example_rows.push(row);
    it.message_ru = message(it.count);
    issues.set(key, it);
  };
  const part: DataPart = { sales: {}, money: {} };
  const seen = new Map<string, number>();
  const keys: string[] = [];
  let loaded = 0;
  let dropped = 0;
  let dupInFile = 0;
  const unmapped = new Map<string, { direction: 'in' | 'out'; category: string; rows: number }>();
  const currencies = new Set<string>();
  const months = new Set<string>();
  const header = (field: string) => map[field] ?? null;
  const orderIds = new Map<string, Set<string>>();
  let orderFilled = 0;

  f.rows.forEach((r, i) => {
    const rowNo = i + 2;
    const rawDate = cell(r, 'date') ?? '';
    if (/итого|всего/i.test(r.join(' '))) {
      add('total_row', 'error', null, rowNo, (n) => `Строки итогов пропущены: ${n}`);
      dropped++;
      return;
    }
    if (!rawDate) {
      add('empty_date', 'error', header('date'), rowNo, (n) => `Пустая дата в ${rowsWord(n)}`);
      dropped++;
      return;
    }
    const date = parseDate(rawDate, m.date_format);
    if (!date) {
      add('bad_date', 'error', header('date'), rowNo, (n) => `Не удалось прочитать дату в ${rowsWord(n)}`);
      dropped++;
      return;
    }
    if (date > TODAY) {
      add('date_future', 'error', header('date'), rowNo, (n) => `Дата в будущем в ${rowsWord(n)}`);
      dropped++;
      return;
    }
    const cur = cell(r, 'currency');
    if (cur) currencies.add(cur.toUpperCase());
    const p = date.slice(0, 7);
    const day = Number(date.slice(8, 10));

    if (m.kind === 'sales') {
      const product = cell(r, 'product');
      if (!product) {
        add('empty_product', 'error', header('product'), rowNo, (n) => `Пустой товар в ${rowsWord(n)}`);
        dropped++;
        return;
      }
      let qty = 1;
      if (map.quantity) {
        const q = parseNum(cell(r, 'quantity'), m.decimal_separator);
        if (q === null) {
          add('empty_quantity', 'error', header('quantity'), rowNo, (n) => `Пустое количество в ${rowsWord(n)}`);
          dropped++;
          return;
        }
        if (Number.isNaN(q)) {
          add('bad_quantity', 'error', header('quantity'), rowNo, (n) => `Не число в количестве: ${n} ${n % 10 === 1 && n % 100 !== 11 ? 'строка' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 'строки' : 'строк'}`);
          dropped++;
          return;
        }
        qty = q;
      }
      let amount = map.amount ? parseNum(cell(r, 'amount'), m.decimal_separator) : null;
      if (Number.isNaN(amount)) {
        add('bad_amount', 'error', header('amount'), rowNo, (n) => `Не число в сумме: ${n} ${n % 10 === 1 && n % 100 !== 11 ? 'строка' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 'строки' : 'строк'}`);
        dropped++;
        return;
      }
      if (amount === null) {
        const price = map.unit_price ? parseNum(cell(r, 'unit_price'), m.decimal_separator) : null;
        if (price === null || Number.isNaN(price)) {
          add(price === null ? 'empty_amount' : 'bad_amount', 'error', header(map.unit_price ? 'unit_price' : 'amount'), rowNo, (n) => `Нет суммы и цены в ${rowsWord(n)}`);
          dropped++;
          return;
        }
        amount = r2(price * qty);
      } else if (qty < 0 && amount > 0) amount = -amount;
      if (qty === 0) {
        add('zero_quantity', 'error', header('quantity'), rowNo, (n) => `Количество 0 при ненулевой сумме: ${n} ${n % 10 === 1 && n % 100 !== 11 ? 'строка' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 'строки' : 'строк'}`);
        dropped++;
        return;
      }
      if (Math.abs(amount) > 1e12) {
        add('huge_number', 'error', header('amount'), rowNo, (n) => `Слишком большие числа: ${n} ${n % 10 === 1 && n % 100 !== 11 ? 'строка' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 'строки' : 'строк'}`);
        dropped++;
        return;
      }
      if (qty < 0) add('returns', 'warning', header('quantity'), rowNo, (n) => `Возвраты (отрицательное количество): ${n}`);
      for (const opt of ['customer', 'channel'] as const)
        if (map[opt] && !cell(r, opt)) add('empty_optional', 'warning', header(opt), rowNo, (n) => `Не заполнено поле «${header(opt)}» в ${rowsWord(n)}`);
      const unitCost = map.unit_cost ? parseNum(cell(r, 'unit_cost'), m.decimal_separator) : null;
      if (map.unit_cost && (unitCost === null || Number.isNaN(unitCost) || unitCost < 0))
        add('bad_unit_cost', 'warning', header('unit_cost'), rowNo, (n) => `Себестоимость не прочитана в ${rowsWord(n)}`);
      const key = ['s', date, product.toLowerCase(), qty, amount, cell(r, 'customer') ?? '', cell(r, 'channel') ?? '', unitCost ?? '', cell(r, 'order_id') ?? ''].join('\u001f');
      const dupIdx = seen.get(key) ?? 0;
      seen.set(key, dupIdx + 1);
      if (dupIdx === 0 && ctx.existingKeys.has(key)) {
        add('duplicate_existing', 'info', null, rowNo, (n) => `Строки уже были загружены раньше и пропущены: ${n}`);
        dropped++;
        return;
      }
      if (dupIdx > 0) {
        dupInFile++;
        add('exact_duplicates', 'warning', null, rowNo, (n) => `Повторяющиеся строки внутри файла: ${n}`);
      }
      keys.push(key);
      const sm = (part.sales[p] ??= emptySalesMonth());
      sm.revenue = r2(sm.revenue + amount);
      sm.units += qty;
      sm.rows += 1;
      sm.lastDay = Math.max(sm.lastDay, day);
      const pr = (sm.products[product] ??= { rev: 0, qty: 0, cost: map.unit_cost ? 0 : null });
      pr.rev = r2(pr.rev + amount);
      pr.qty += qty;
      if (pr.cost !== null && unitCost !== null && !Number.isNaN(unitCost)) pr.cost = r2(pr.cost + unitCost * qty);
      if (map.channel && cell(r, 'channel')) (sm.channels ??= {})[cell(r, 'channel')!] = r2((sm.channels?.[cell(r, 'channel')!] ?? 0) + amount);
      if (map.customer && cell(r, 'customer')) (sm.customers ??= {})[cell(r, 'customer')!] = r2((sm.customers?.[cell(r, 'customer')!] ?? 0) + amount);
      const oid = cell(r, 'order_id');
      if (oid) {
        orderFilled++;
        if (!orderIds.has(p)) orderIds.set(p, new Set());
        orderIds.get(p)!.add(oid);
      }
      months.add(p);
      loaded++;
      return;
    }

    // Деньги: ровно один способ направления (R21).
    let direction: 'in' | 'out';
    let amount: number;
    if (map.amount_in || map.amount_out) {
      const a = parseNum(cell(r, 'amount_in'), m.decimal_separator);
      const b = parseNum(cell(r, 'amount_out'), m.decimal_separator);
      const hasA = a !== null && !Number.isNaN(a) && a !== 0;
      const hasB = b !== null && !Number.isNaN(b) && b !== 0;
      if (hasA && hasB) {
        add('both_directions', 'error', null, rowNo, (n) => `Заполнены и «Приход», и «Расход» в ${rowsWord(n)}`);
        dropped++;
        return;
      }
      if (!hasA && !hasB) {
        add('no_amount', 'error', null, rowNo, (n) => `Нет суммы ни в «Приходе», ни в «Расходе»: ${n} ${n % 10 === 1 && n % 100 !== 11 ? 'строка' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 'строки' : 'строк'}`);
        dropped++;
        return;
      }
      direction = hasA ? 'in' : 'out';
      amount = Math.abs((hasA ? a : b) as number);
    } else if (m.direction_from_sign) {
      const v = parseNum(cell(r, 'amount'), m.decimal_separator);
      if (v === null) {
        add('empty_amount', 'error', header('amount'), rowNo, (n) => `Пустая сумма в ${rowsWord(n)}`);
        dropped++;
        return;
      }
      if (Number.isNaN(v)) {
        add('bad_amount', 'error', header('amount'), rowNo, (n) => `Не число в сумме: ${n} ${n % 10 === 1 && n % 100 !== 11 ? 'строка' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 'строки' : 'строк'}`);
        dropped++;
        return;
      }
      if (v === 0) {
        // Паспорт v1.2.4: сумма 0 при направлении по знаку отбрасывается с кодом amount_not_positive (error).
        add('amount_not_positive', 'error', header('amount'), rowNo, (n) => `Нулевая сумма в ${rowsWord(n)}: строки пропущены`);
        dropped++;
        return;
      }
      direction = v > 0 ? 'in' : 'out';
      amount = Math.abs(v);
    } else {
      const raw = cell(r, 'direction') ?? '';
      const v = parseNum(cell(r, 'amount'), m.decimal_separator);
      if (!raw) {
        add('empty_direction', 'error', header('direction'), rowNo, (n) => `Пустое направление в ${rowsWord(n)}`);
        dropped++;
        return;
      }
      const dv = m.direction_values!;
      const norm = (x: string) => x.trim().toLowerCase();
      if (dv.in.map(norm).includes(norm(raw))) direction = 'in';
      else if (dv.out.map(norm).includes(norm(raw))) direction = 'out';
      else {
        add('unknown_direction', 'error', header('direction'), rowNo, (n) => `Неизвестное направление в ${rowsWord(n)}`);
        dropped++;
        return;
      }
      if (v === null) {
        add('empty_amount', 'error', header('amount'), rowNo, (n) => `Пустая сумма в ${rowsWord(n)}`);
        dropped++;
        return;
      }
      if (Number.isNaN(v)) {
        add('bad_amount', 'error', header('amount'), rowNo, (n) => `Не число в сумме: ${n} ${n % 10 === 1 && n % 100 !== 11 ? 'строка' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 'строки' : 'строк'}`);
        dropped++;
        return;
      }
      if (v <= 0) {
        add('amount_not_positive', 'error', header('amount'), rowNo, (n) => `Сумма не больше нуля в ${rowsWord(n)}`);
        dropped++;
        return;
      }
      amount = v;
    }
    const category = (map.category ? cell(r, 'category') : '') || (direction === 'in' ? 'Поступления (без статьи)' : 'Выплаты (без статьи)');
    const counterparty = map.counterparty ? cell(r, 'counterparty') || null : null;
    const key = ['m', date, r2(amount), direction, category.toLowerCase(), counterparty ?? ''].join('\u001f');
    const dupIdx = seen.get(key) ?? 0;
    seen.set(key, dupIdx + 1);
    if (dupIdx === 0 && ctx.existingKeys.has(key)) {
      add('duplicate_existing', 'info', null, rowNo, (n) => `Строки уже были загружены раньше и пропущены: ${n}`);
      dropped++;
      return;
    }
    if (dupIdx > 0) {
      dupInFile++;
      add('exact_duplicates', 'warning', null, rowNo, (n) => `Повторяющиеся строки внутри файла: ${n}`);
    }
    if (map.category && !ctx.classOf(direction, category).mapped) {
      const k = `${direction}|${category}`;
      const u = unmapped.get(k) ?? { direction, category, rows: 0 };
      u.rows++;
      unmapped.set(k, u);
    }
    keys.push(key);
    const mm = (part.money[p] ??= { lines: [], rows: 0, lastDay: 0 });
    const line: MoneyLine = { direction, category, counterparty, amount: r2(amount) };
    mm.lines.push(line);
    mm.rows++;
    mm.lastDay = Math.max(mm.lastDay, day);
    months.add(p);
    loaded++;
  });

  // Число продаж по order_id, если он заполнен у ≥ 95 % строк (R18).
  for (const [p, sm] of Object.entries(part.sales)) {
    const byOrder = loaded > 0 && orderFilled / loaded >= 0.95 && orderIds.has(p);
    sm.count = byOrder ? orderIds.get(p)!.size : sm.rows;
    const costs = Object.values(sm.products).map((x) => x.cost);
    sm.cost = costs.some((c) => c === null) ? null : r2(costs.reduce<number>((a, b) => a + (b ?? 0), 0));
  }

  // Коды уровня файла (R9): column = null, count = число загруженных строк.
  const fileLevel = (code: string, message: string, count = loaded) => {
    if (count > 0) issues.set(code, { code: code as Issue['code'], severity: 'warning', column: null, count, example_rows: [], message_ru: message });
  };
  if (m.kind === 'sales' && !map.quantity) fileLevel('quantity_defaulted', 'Столбца количества нет: в каждой строке принято количество 1');
  if (m.kind === 'sales' && !map.amount && map.unit_price) fileLevel('amount_computed', 'Сумма строки посчитана как «Цена» × «Количество»');
  if (m.kind === 'money' && (map.amount_in || map.amount_out)) fileLevel('direction_from_columns', 'Направление определено по столбцам «Приход» и «Расход»');
  if (m.kind === 'money' && m.direction_from_sign) fileLevel('direction_from_sign', 'Направление определено по знаку суммы: «+» — приход, «−» — расход');
  if (m.kind === 'money' && !map.category) fileLevel('category_defaulted', 'Статьи нет в файле: строкам присвоена категория по умолчанию');
  if (f.blank > 0) fileLevel('blank_rows', `Пустые строки пропущены: ${f.blank}`, f.blank);
  const otherCur = [...currencies].filter((c) => c !== ctx.currency);
  if (otherCur.length) fileLevel('currency_mismatch', `В файле есть валюта ${otherCur.join(', ')}, а валюта компании — ${ctx.currency}. Суммы загружены как есть`);
  const ms = [...months].sort();
  if (ms.length > 1) {
    const gaps: string[] = [];
    for (let p = ms[0]; p <= ms[ms.length - 1]; p = addMonths(p, 1)) if (!months.has(p)) gaps.push(p);
    if (gaps.length) fileLevel('month_gaps', `Нет данных за месяцы: ${gaps.join(', ')}`, gaps.length);
  }
  if (unmapped.size) {
    const n = [...unmapped.values()].reduce((a, u) => a + u.rows, 0);
    issues.set('unmapped_categories', { code: 'unmapped_categories', severity: 'warning', column: header('category'), count: n, example_rows: [], message_ru: `Статьи без класса: ${[...unmapped.values()].map((u) => `«${u.category}»`).join(', ')} — учтены по умолчанию (приход — выручка, расход — операционный расход)` });
  }

  const total = f.rows.length;
  const failed = total > 0 && dropped / total > 0.5;
  const list = [...issues.values()];
  if (failed) list.unshift({ code: 'too_many_dropped', severity: 'error', column: null, count: dropped, example_rows: [], message_ru: `Отброшено ${ruNum(dropped)} строк из ${ruNum(total)}: файл не загружен` });

  const report: ImportResult['report'] = {
    kind: m.kind,
    status: failed ? 'failed' : 'done',
    rows_total: total,
    rows_loaded: failed ? 0 : loaded,
    rows_dropped: failed ? total : dropped,
    issues: list,
    period_from: failed || !ms.length ? null : ms[0],
    period_to: failed || !ms.length ? null : ms[ms.length - 1],
    error_message_ru: failed ? 'Больше половины строк не прошли проверку. Проверьте сопоставление столбцов и строку заголовка.' : null,
    summary_ru: failed
      ? `Файл не загружен: из ${ruNum(total)} строк отброшено ${ruNum(dropped)}.`
      : `Загружено ${ruNum(loaded)} строк из ${ruNum(total)}${dropped ? `, отброшено ${ruNum(dropped)}` : ''}${dupInFile ? `, точных дублей внутри файла ${ruNum(dupInFile)}` : ''}.`,
    exact_duplicate_rows: dupInFile,
    ...(m.kind === 'money' && unmapped.size
      ? { unmapped_categories: [...unmapped.values()].map((u) => ({ ...u, suggested_cost_class: suggestClass(u.direction, u.category) })) }
      : {}),
  };
  return { part: failed ? { sales: {}, money: {} } : part, report, keys: failed ? [] : keys };
}

/** Подсказка класса по названию статьи [допущение: словарь importer во вход не попал]. */
function suggestClass(dir: 'in' | 'out', category: string): keyof typeof COST_CLASS_LABELS {
  const c = category.toLowerCase();
  if (dir === 'in') return /кредит|займ|заём|инвест/.test(c) ? 'financing' : /возврат|процент|прочие/.test(c) ? 'other_income' : 'revenue';
  if (/закуп|товар|сырь|материал|поставщ/.test(c)) return 'cogs';
  if (/налог|ндс|ипн|сбор/.test(c)) return 'tax';
  if (/оборудован|ремонт помещ|техник|авто/.test(c)) return 'capex';
  if (/кредит|займ|дивиденд|заём/.test(c)) return 'financing';
  return 'opex';
}

function rowsWord(n: number): string {
  const m10 = n % 10, m100 = n % 100;
  const w = m10 === 1 && m100 !== 11 ? 'строке' : 'строках';
  return `${n} ${w}`;
}
