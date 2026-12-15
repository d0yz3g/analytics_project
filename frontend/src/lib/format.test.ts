/** Единый формат чисел: «−14,6 %», знак минуса U+2212, неразрывные пробелы. */
import { describe, expect, it } from 'vitest';
import { formatDelta, formatMoney, formatMoneyShort, formatNumber, formatPct, formatPp, formatScore, formatValue } from './format';

const N = ' ';

describe('формат чисел', () => {
  it('проценты: «−14,6 %», плюс по запросу, ноль без знака', () => {
    expect(formatPct(-14.6)).toBe(`−14,6${N}%`);
    expect(formatPct(-14.63)).toBe(`−14,6${N}%`);
    expect(formatPct(3.2, { sign: true })).toBe(`+3,2${N}%`);
    expect(formatPct(0.01, { sign: true })).toBe(`0,0${N}%`);
    expect(formatPct(null)).toBe('—');
  });
  it('п. п., деньги, кратко', () => {
    expect(formatPp(-1.25)).toBe(`−1,3${N}п.${N}п.`);
    expect(formatMoney(-2223866, 'KZT')).toBe(`−2${N}223${N}866${N}₸`);
    expect(formatMoneyShort(11538773, 'KZT')).toBe(`11,5${N}млн${N}₸`);
    expect(formatMoneyShort(-950000, 'RUB')).toBe(`−950${N}тыс.${N}₽`);
    expect(formatMoneyShort(-2.2e6, 'KZT', { sign: true })).toBe(`−2,2${N}млн${N}₸`);
  });
  it('единицы реестра и изменения', () => {
    expect(formatValue(24.94, 'pct', 'KZT')).toBe(`24,9${N}%`);
    expect(formatValue(1.44, 'months', 'KZT')).toBe(`1,4${N}мес.`);
    expect(formatDelta(-16.16, null, 'money')).toBe(`−16,2${N}%`);
    expect(formatDelta(null, -7.4, 'pct')).toBe(`−7,4${N}п.${N}п.`);
    expect(formatScore(6)).toBe('6,0');
    expect(formatNumber(1234567)).toBe(`1${N}234${N}567`);
  });
});
