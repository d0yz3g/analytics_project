/** Работа со списком Indicator: выборка по ключу и периоду, направление изменения по better (R20). */
import type { Anomaly, Indicator, IndicatorRegistryItem } from '../contracts/generated';
import type { Trend } from '../design-system';
import { formatDelta, formatMoneyShort } from './format';
import type { Currency } from '../contracts/generated';

export type Registry = Map<string, IndicatorRegistryItem>;

export class IndicatorIndex {
  private map = new Map<string, Map<string, Indicator>>();
  readonly periods: string[];
  private incomplete = new Set<string>();

  constructor(list: Indicator[]) {
    const ps = new Set<string>();
    for (const i of list) {
      if (!this.map.has(i.key)) this.map.set(i.key, new Map());
      this.map.get(i.key)!.set(i.period, i);
      ps.add(i.period);
      if (!i.period_complete) this.incomplete.add(i.period);
    }
    this.periods = [...ps].sort();
  }

  get(key: string, period: string): Indicator | null {
    return this.map.get(key)?.get(period) ?? null;
  }

  has(key: string): boolean {
    return this.map.has(key);
  }

  /** Ряд значений по периодам (null, если за период показателя нет — не ноль). */
  series(key: string, periods: string[] = this.periods): (number | null)[] {
    return periods.map((p) => this.get(key, p)?.value ?? null);
  }

  /** Месяц неполный (period_complete = false): значение есть, сравнивать с прошлым месяцем нельзя. */
  isIncomplete(period: string): boolean {
    return this.incomplete.has(period);
  }

  get latest(): string | null {
    return this.periods[this.periods.length - 1] ?? null;
  }

  /** Последний полный месяц — период по умолчанию на главной и в мониторинге. */
  get latestComplete(): string | null {
    return [...this.periods].reverse().find((p) => !this.incomplete.has(p)) ?? this.latest;
  }
}

/** Хорошее ли изменение: по полю better реестра; better = null — нейтрально (R20). */
export function trendOf(item: IndicatorRegistryItem | undefined, change: number | null): Trend {
  if (!item || change === null || change === 0 || item.better === null) return 'neutral';
  return (change > 0) === (item.better === 'up') ? 'good' : 'bad';
}

export function directionOf(change: number | null): 'up' | 'down' | 'flat' {
  if (change === null || change === 0) return 'flat';
  return change > 0 ? 'up' : 'down';
}

/** Отклонение: тревога (против better), «лучше ожидаемого» (по better) или без оценки (better = null). R20. */
export type AnomalyKind = 'alarm' | 'better' | 'neutral';
export function anomalyKind(a: Anomaly, reg: Registry | undefined): AnomalyKind {
  const better = reg?.get(a.indicator_key)?.better ?? null;
  if (better === null) return 'neutral';
  return a.direction === better ? 'better' : 'alarm';
}

/** Последние n периодов, заканчивая выбранным. */
export function windowTo(periods: string[], end: string, n: number): string[] {
  const i = periods.indexOf(end);
  return periods.slice(Math.max(0, i - n + 1), i + 1);
}

/**
 * Подпись изменения к прошлому месяцу. Процент от базы около нуля или при смене знака
 * вводит в заблуждение (например, «−4 392 %»), поэтому для денег тогда показываем сумму.
 */
export function deltaText(ind: Indicator, unit: IndicatorRegistryItem['unit'], currency: Currency): string {
  if (unit === 'money' && ind.prev_value !== null && ind.change_abs !== null) {
    const unstable = ind.prev_value === 0 || ind.prev_value * ind.value < 0 || Math.abs(ind.change_pct ?? 0) > 200;
    if (unstable) return formatMoneyShort(ind.change_abs, currency, { sign: true });
  }
  return formatDelta(ind.change_pct, ind.change_abs, unit);
}

/** Изменение, по которому судят о направлении: для процентных показателей — в п. п. */
export function changeOf(ind: Indicator | null, unit: IndicatorRegistryItem['unit']): number | null {
  if (!ind) return null;
  return unit === 'pct' ? ind.change_abs : ind.change_pct;
}
