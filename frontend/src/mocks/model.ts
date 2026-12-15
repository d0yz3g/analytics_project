/**
 * Модель данных моков: помесячные агрегаты очищенных строк (SaleRow, MoneyRow) компании.
 * Из них «модули» моков (src/mocks/engine) считают показатели, отклонения, прогноз, колесо и диагностику
 * по формулам реестра показателей. Исходные строки не хранятся — как и в системе (паспорт, раздел 3).
 */
import type { CostClass } from '../contracts/generated';

export interface SalesMonth {
  revenue: number;
  units: number;
  /** Число продаж (по order_id или по строкам — R18). */
  count: number;
  /** Σ quantity·unit_cost; null — unit_cost не заполнен. */
  cost: number | null;
  products: Record<string, { rev: number; qty: number; cost: number | null }>;
  channels: Record<string, number> | null;
  /** Выручка по клиентам; null — столбца «Клиент» нет. */
  customers: Record<string, number> | null;
  rows: number;
  /** Последний день месяца, за который есть строки. */
  lastDay: number;
}

export interface MoneyLine {
  direction: 'in' | 'out';
  category: string;
  counterparty: string | null;
  amount: number;
}

export interface MoneyMonth {
  lines: MoneyLine[];
  rows: number;
  lastDay: number;
}

/** Данные одного источника (одной загрузки или базового набора). */
export interface DataPart {
  sales: Record<string, SalesMonth>;
  money: Record<string, MoneyMonth>;
}

export interface CategoryClass {
  direction: 'in' | 'out';
  category: string;
  cost_class: CostClass;
}

/** Объединённые данные компании с классами статей. */
export interface CompanyData extends DataPart {
  classOf: (direction: 'in' | 'out', category: string) => CostClass;
  /** Источник себестоимости выбран один раз на компанию (R18). */
  cogsFromUnitCost: boolean;
  openingBalance: { amount: number; date: string } | null;
}

export function emptySalesMonth(): SalesMonth {
  return { revenue: 0, units: 0, count: 0, cost: null, products: {}, channels: null, customers: null, rows: 0, lastDay: 0 };
}

/** Сложение источников (повторные загрузки пополняют данные). */
export function mergeParts(parts: DataPart[]): DataPart {
  const out: DataPart = { sales: {}, money: {} };
  for (const part of parts) {
    for (const [p, s] of Object.entries(part.sales)) {
      const t = (out.sales[p] ??= emptySalesMonth());
      t.revenue += s.revenue;
      t.units += s.units;
      t.count += s.count;
      t.cost = s.cost === null && t.cost === null ? null : (t.cost ?? 0) + (s.cost ?? 0);
      for (const [k, v] of Object.entries(s.products)) {
        const pr = (t.products[k] ??= { rev: 0, qty: 0, cost: null });
        pr.rev += v.rev;
        pr.qty += v.qty;
        pr.cost = v.cost === null && pr.cost === null ? null : (pr.cost ?? 0) + (v.cost ?? 0);
      }
      if (s.channels) {
        t.channels ??= {};
        for (const [k, v] of Object.entries(s.channels)) t.channels[k] = (t.channels[k] ?? 0) + v;
      }
      if (s.customers) {
        t.customers ??= {};
        for (const [k, v] of Object.entries(s.customers)) t.customers[k] = (t.customers[k] ?? 0) + v;
      }
      t.rows += s.rows;
      t.lastDay = Math.max(t.lastDay, s.lastDay);
    }
    for (const [p, m] of Object.entries(part.money)) {
      const t = (out.money[p] ??= { lines: [], rows: 0, lastDay: 0 });
      t.lines.push(...m.lines);
      t.rows += m.rows;
      t.lastDay = Math.max(t.lastDay, m.lastDay);
    }
  }
  return out;
}
