/**
 * Единый формат чисел интерфейса: десятичная запятая, неразрывный пробел между разрядами,
 * знак минуса «−» (U+2212) и неразрывный пробел перед «%»: «−14,6 %», «+3,2 п. п.», «−2 223 866 ₸».
 * Все числа на страницах выводятся только через эти функции.
 * Исключение — тексты, пришедшие с сервера (отчёт Ч9, драйверы колеса, гипотезы): их числа не переформатируются.
 */
import type { Currency, IndicatorRegistryItem } from '../contracts/generated';

export const MINUS = '−';
export const NBSP = ' ';

type Unit = IndicatorRegistryItem['unit'];

export const CURRENCIES: { code: Currency; label: string; symbol: string }[] = [
  { code: 'KZT', label: 'Тенге', symbol: '₸' },
  { code: 'RUB', label: 'Рубль', symbol: '₽' },
  { code: 'USD', label: 'Доллар США', symbol: '$' },
  { code: 'EUR', label: 'Евро', symbol: '€' },
];

export function currencySymbol(c: Currency): string {
  return CURRENCIES.find((x) => x.code === c)?.symbol ?? c;
}

const formatters = new Map<string, Intl.NumberFormat>();
function nf(min: number, max: number): Intl.NumberFormat {
  const key = `${min}:${max}`;
  let f = formatters.get(key);
  if (!f) {
    f = new Intl.NumberFormat('ru-RU', { minimumFractionDigits: min, maximumFractionDigits: max, useGrouping: true });
    formatters.set(key, f);
  }
  return f;
}

const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

/** Модуль числа по-русски: «1 234,5». Разделитель разрядов — неразрывный пробел. */
function body(abs: number, min: number, max: number): string {
  return nf(min, max)
    .format(abs)
    .replace(/[\s ]/g, NBSP);
}

/**
 * Число со знаком: «−14,6». sign=true — плюс у положительных («+14,6»).
 * Значение, которое округляется до нуля, выводится без знака.
 */
export function formatNumber(value: number | null | undefined, digits = 0, opts: { sign?: boolean; minDigits?: number } = {}): string {
  if (!isNum(value)) return '—';
  const text = body(Math.abs(value), opts.minDigits ?? 0, digits);
  const zero = Number(Math.abs(value).toFixed(digits)) === 0;
  const s = zero ? '' : value < 0 ? MINUS : opts.sign ? '+' : '';
  return s + text;
}

/** Проценты (число 0..100): «−14,6 %». */
export function formatPct(value: number | null | undefined, opts: { sign?: boolean; digits?: number } = {}): string {
  if (!isNum(value)) return '—';
  const d = opts.digits ?? 1;
  return `${formatNumber(value, d, { sign: opts.sign, minDigits: d })}${NBSP}%`;
}

/** Процентные пункты: «+1,2 п. п.». */
export function formatPp(value: number | null | undefined, opts: { sign?: boolean } = { sign: true }): string {
  if (!isNum(value)) return '—';
  return `${formatNumber(value, 1, { sign: opts.sign, minDigits: 1 })}${NBSP}п.${NBSP}п.`;
}

/** Деньги полностью: «−2 223 866 ₸». null — «—», не ноль. */
export function formatMoney(value: number | null | undefined, currency: Currency, opts: { sign?: boolean } = {}): string {
  if (!isNum(value)) return '—';
  return `${formatNumber(value, 0, opts)}${NBSP}${currencySymbol(currency)}`;
}

/** Деньги кратко: «12,4 млн ₸», «−950 тыс. ₸». */
export function formatMoneyShort(value: number | null | undefined, currency: Currency, opts: { sign?: boolean; symbol?: boolean } = {}): string {
  if (!isNum(value)) return '—';
  const abs = Math.abs(value);
  const sym = opts.symbol === false ? '' : `${NBSP}${currencySymbol(currency)}`;
  const sign = (v: number) => formatNumber(value < 0 ? -v : v, 1, { sign: opts.sign });
  if (abs >= 1e9) return `${sign(abs / 1e9)}${NBSP}млрд${sym}`;
  if (abs >= 1e6) return `${sign(abs / 1e6)}${NBSP}млн${sym}`;
  if (abs >= 1e4) return `${formatNumber(value < 0 ? -abs / 1e3 : abs / 1e3, 0, { sign: opts.sign })}${NBSP}тыс.${sym}`;
  return `${formatNumber(value, 0, { sign: opts.sign })}${sym}`;
}

export function formatInt(n: number | null | undefined): string {
  return formatNumber(n, 0);
}

/** Балл колеса 0..10: «6,5». */
export function formatScore(n: number | null | undefined): string {
  return formatNumber(n, 1, { minDigits: 1 });
}

/** Значение показателя по единице реестра. */
export function formatValue(value: number | null | undefined, unit: Unit, currency: Currency, short = true): string {
  if (!isNum(value)) return '—';
  switch (unit) {
    case 'money':
      return short ? formatMoneyShort(value, currency) : formatMoney(value, currency);
    case 'pct':
      return formatPct(value);
    case 'months':
      return `${formatNumber(value, 1)}${NBSP}мес.`;
    case 'ratio':
      return formatNumber(value, 2);
    default:
      return formatNumber(value, 0);
  }
}

/** Изменение к базе: для процентных показателей — в п. п. (change_abs), для остальных — в % (change_pct). */
export function formatDelta(pct: number | null, abs: number | null, unit: Unit): string {
  if (unit === 'pct') return abs === null ? '—' : formatPp(abs);
  return pct === null ? '—' : formatPct(pct, { sign: true });
}

const MONTHS_SHORT = ['янв', 'фев', 'мар', 'апр', 'май', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
const MONTHS_FULL = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'];
const MONTHS_GEN = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];

/** «2026-10» → «окт 26» (оси) или «Октябрь 2026» (заголовки). */
export function formatPeriod(p: string | null | undefined, style: 'short' | 'long' = 'long'): string {
  if (!p) return '—';
  const [y, m] = p.split('-').map(Number);
  if (!y || !m) return p;
  return style === 'short' ? `${MONTHS_SHORT[m - 1]}${NBSP}${String(y).slice(2)}` : `${MONTHS_FULL[m - 1]} ${y}`;
}

/** «2026-09» → «сентября 2026». */
export function formatPeriodGenitive(p: string): string {
  const [y, m] = p.split('-').map(Number);
  return y && m ? `${MONTHS_GEN[m - 1]} ${y}` : p;
}

export function formatDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' }).format(d);
}

export function formatDate(iso: string): string {
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long', year: 'numeric' }).format(d);
}

export function pluralRu(n: number, one: string, few: string, many: string): string {
  const m10 = Math.abs(n) % 10;
  const m100 = Math.abs(n) % 100;
  if (m10 === 1 && m100 !== 11) return one;
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few;
  return many;
}
