/**
 * Имитация модуля monitoring: 29 показателей реестра по формулам formula_ru (registries/indicator_registry.json)
 * и правилу R1 (изменения к прошлому месяцу и к тому же месяцу прошлого года).
 * Показатель, который не рассчитывается, не выдаётся (а не равен нулю).
 */
import type { Indicator, IndicatorKey } from '../../contracts/generated';
import type { CompanyData } from '../model';
import { addMonths, daysInMonth, mean, r2, sd, sum } from '../util';

export type Series = Map<IndicatorKey, Map<string, number>>;

export function dataPeriods(d: Pick<CompanyData, 'sales' | 'money'>): string[] {
  return [...new Set([...Object.keys(d.sales), ...Object.keys(d.money)])].sort();
}

/** Месяц неполный: данные обрываются раньше конца месяца больше чем на 2 дня. */
export function isComplete(d: CompanyData, p: string): boolean {
  const last = Math.max(d.sales[p]?.lastDay ?? 0, d.money[p]?.lastDay ?? 0);
  return last >= daysInMonth(p) - 2;
}

function outByClass(d: CompanyData, p: string, cls: string[]): number | null {
  const m = d.money[p];
  if (!m) return null;
  return sum(m.lines.filter((l) => l.direction === 'out' && cls.includes(d.classOf('out', l.category))).map((l) => l.amount));
}

/** Пересчитывает все показатели (значения) по месяцам. */
export function computeSeries(d: CompanyData): Series {
  const periods = dataPeriods(d);
  const s: Series = new Map();
  const set = (k: IndicatorKey, p: string, v: number | null | undefined) => {
    if (v === null || v === undefined || !Number.isFinite(v)) return;
    if (!s.has(k)) s.set(k, new Map());
    s.get(k)!.set(p, v);
  };
  const salesPeriods = Object.keys(d.sales).sort();
  const moneyPeriods = Object.keys(d.money).sort();
  const firstSales = salesPeriods[0];
  const hasCustomers = salesPeriods.some((p) => d.sales[p].customers && Object.keys(d.sales[p].customers!).length);

  // Первая и последняя покупка клиентов (для новых, ушедших и повторных).
  const buyMonths = new Map<string, string[]>();
  for (const p of salesPeriods)
    for (const [c, v] of Object.entries(d.sales[p].customers ?? {})) if (v > 0) buyMonths.set(c, [...(buyMonths.get(c) ?? []), p]);

  let balance = d.openingBalance?.amount ?? 0;
  const openMonth = d.openingBalance?.date.slice(0, 7);

  for (const p of periods) {
    const sm = d.sales[p];
    const mm = d.money[p];
    const rev = sm ? sm.revenue : null;
    let cogs: number | null = null;
    if (d.cogsFromUnitCost) cogs = sm?.cost ?? null;
    else cogs = outByClass(d, p, ['cogs']);
    const opex = outByClass(d, p, ['opex']);
    const tax = outByClass(d, p, ['tax']);

    if (sm) {
      set('revenue', p, r2(sm.revenue));
      set('units_sold', p, Math.round(sm.units));
      set('sales_count', p, Math.round(sm.count));
      if (sm.count > 0) set('avg_check', p, r2(sm.revenue / sm.count));
      if (sm.revenue > 0) {
        const top = Math.max(0, ...Object.values(sm.products).map((x) => x.rev));
        set('top_product_share_pct', p, r2((top / sm.revenue) * 100));
        if (sm.channels && Object.keys(sm.channels).length) set('top_channel_share_pct', p, r2((Math.max(0, ...Object.values(sm.channels)) / sm.revenue) * 100));
      }
      if (hasCustomers) {
        const cust = sm.customers ?? {};
        const active = Object.keys(cust);
        set('active_customers', p, active.length);
        if (p !== firstSales) {
          set('new_customers', p, [...buyMonths.values()].filter((ms) => ms[0] === p).length);
          const earlier = active.filter((c) => (buyMonths.get(c) ?? []).some((m) => m < p)).length;
          if (active.length) set('repeat_customer_share_pct', p, r2((earlier / active.length) * 100));
        }
        if (salesPeriods.indexOf(p) >= 3) {
          const m3 = addMonths(p, -3);
          const after = [addMonths(p, -2), addMonths(p, -1), p];
          set('churned_customers', p, [...buyMonths.values()].filter((ms) => ms.includes(m3) && !ms.some((m) => after.includes(m))).length);
        }
        if (sm.revenue > 0) {
          const vals = Object.values(cust).map((v) => Math.max(0, v)).sort((a, b) => b - a);
          set('top_customer_share_pct', p, r2(((vals[0] ?? 0) / sm.revenue) * 100));
          set('top3_customer_share_pct', p, r2((sum(vals.slice(0, 3)) / sm.revenue) * 100));
        }
      }
      const win = salesPeriods.filter((x) => x <= p && x > addMonths(p, -12));
      if (win.length >= 6) {
        const vals = win.map((x) => d.sales[x].revenue);
        if (mean(vals) > 0) set('revenue_volatility_pct', p, r2((sd(vals) / mean(vals)) * 100));
      }
    }
    if (cogs !== null) set('cogs', p, r2(cogs));
    if (rev !== null && cogs !== null) {
      set('gross_profit', p, r2(rev - cogs));
      if (rev > 0) {
        set('gross_margin_pct', p, r2(((rev - cogs) / rev) * 100));
        set('cogs_share_pct', p, r2((cogs / rev) * 100));
      }
    }
    if (mm) {
      const cin = sum(mm.lines.filter((l) => l.direction === 'in').map((l) => l.amount));
      const cout = sum(mm.lines.filter((l) => l.direction === 'out').map((l) => l.amount));
      set('opex', p, r2(opex ?? 0));
      set('tax', p, r2(tax ?? 0));
      set('cash_in', p, r2(cin));
      set('cash_out', p, r2(cout));
      set('net_cash_flow', p, r2(cin - cout));
      if (d.openingBalance && openMonth && p >= openMonth) {
        balance += cin - cout;
        set('cash_balance', p, r2(balance));
        const last3 = moneyPeriods.filter((x) => x <= p && x > addMonths(p, -3)).map((x) => outByClass(d, x, ['cogs', 'opex', 'tax']) ?? 0);
        const avg = mean(last3);
        if (avg > 0) set('months_of_cash', p, balance < 0 ? 0 : r2(balance / avg));
      }
      const cogsLines = mm.lines.filter((l) => l.direction === 'out' && d.classOf('out', l.category) === 'cogs');
      const cogsTotal = sum(cogsLines.map((l) => l.amount));
      const byCp = new Map<string, number>();
      for (const l of cogsLines) if (l.counterparty) byCp.set(l.counterparty, (byCp.get(l.counterparty) ?? 0) + l.amount);
      if (byCp.size && cogsTotal > 0) set('top_supplier_share_pct', p, r2((Math.max(...byCp.values()) / cogsTotal) * 100));

      // Доля постоянных расходов: окно 12 месяцев, не меньше 6.
      const win = moneyPeriods.filter((x) => x <= p && x > addMonths(p, -12));
      if (win.length >= 6) {
        const cats = new Set<string>();
        for (const x of win) for (const l of d.money[x].lines) if (l.direction === 'out' && ['cogs', 'opex'].includes(d.classOf('out', l.category))) cats.add(l.category);
        const revSeries = win.map((x) => d.sales[x]?.revenue ?? NaN);
        const fixed: string[] = [];
        for (const c of cats) {
          const series = win.map((x) => sum(d.money[x].lines.filter((l) => l.direction === 'out' && l.category === c).map((l) => l.amount)));
          const m = mean(series);
          if (m <= 0) continue;
          const cv = sd(series) / m;
          const r = corr(series, revSeries);
          if (cv <= 0.1 || (cv <= 0.3 && (r === null || Math.abs(r) < 0.5))) fixed.push(c);
        }
        const total = outByClass(d, p, ['cogs', 'opex']) ?? 0;
        const fixedSum = sum(mm.lines.filter((l) => l.direction === 'out' && fixed.includes(l.category)).map((l) => l.amount));
        if (total > 0) set('fixed_cost_share_pct', p, r2((fixedSum / total) * 100));
      }
    }
    if (rev !== null && cogs !== null && opex !== null && tax !== null) {
      const profit = rev - cogs - opex - tax;
      set('profit', p, r2(profit));
      if (rev > 0) {
        set('profit_margin_pct', p, r2((profit / rev) * 100));
        set('cost_to_revenue_pct', p, r2(((cogs + opex + tax) / rev) * 100));
      }
    }
  }
  return s;
}

function corr(a: number[], b: number[]): number | null {
  if (b.some((x) => !Number.isFinite(x))) return null;
  const ma = mean(a);
  const mb = mean(b);
  const num = sum(a.map((x, i) => (x - ma) * (b[i] - mb)));
  const den = Math.sqrt(sum(a.map((x) => (x - ma) ** 2)) * sum(b.map((x) => (x - mb) ** 2)));
  return den === 0 ? null : num / den;
}

const pct = (a: number, b: number | null) => (b === null || b === 0 ? null : r2(((a - b) / Math.abs(b)) * 100));

/** Indicator по R1: change_abs = value − prev_value; change_pct = change_abs / |prev_value| × 100. */
export function toIndicators(s: Series, complete: (p: string) => boolean, only?: Set<string>): Indicator[] {
  const out: Indicator[] = [];
  for (const [key, byPeriod] of s) {
    for (const [p, value] of [...byPeriod].sort(([a], [b]) => a.localeCompare(b))) {
      if (only && !only.has(p)) continue;
      const prev = byPeriod.get(addMonths(p, -1)) ?? null;
      const yoy = byPeriod.get(addMonths(p, -12)) ?? null;
      out.push({
        key,
        period: p,
        value,
        prev_value: prev,
        change_abs: prev === null ? null : r2(value - prev),
        change_pct: pct(value, prev),
        yoy_value: yoy,
        yoy_change_pct: pct(value, yoy),
        period_complete: complete(p),
      });
    }
  }
  return out;
}

/** Ряды значений по списку Indicator (данные модулей + посчитанные месяцы). */
export function seriesOf(list: Indicator[]): Series {
  const s: Series = new Map();
  for (const i of list) {
    if (!s.has(i.key)) s.set(i.key, new Map());
    s.get(i.key)!.set(i.period, i.value);
  }
  return s;
}
