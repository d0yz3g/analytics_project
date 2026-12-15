/**
 * Имитация модуля monitoring: отклонения (Anomaly, R2) и прогноз (Forecast, R10).
 * Детектор не зависит от better (R20) и не проверяет неполный месяц (R1, v1.1).
 */
import type { Anomaly, Forecast, IndicatorKey } from '../../contracts/generated';
import { addMonths, mean, r2, sd, uuidFrom } from '../util';
import type { Series } from './indicators';

/** Полон ли месяц (Indicator.period_complete); неполный месяц не проверяется и не прогнозируется. */
export type CompleteFn = (period: string) => boolean;

const DETECT: IndicatorKey[] = [
  'revenue',
  'gross_profit',
  'profit',
  'opex',
  'cogs',
  'cash_in',
  'net_cash_flow',
  'cash_balance',
  'avg_check',
  'sales_count',
  'units_sold',
  'new_customers',
  'gross_margin_pct',
  'tax',
];

/**
 * Ожидание: при 13+ месяцах истории — тот же месяц прошлого года, приведённый к уровню
 * последних трёх месяцев (сезонность); иначе — прошлый месяц плюс средний месячный прирост.
 * Разброс σ — по ошибкам такого же ожидания на истории. Отклонение — выход за ожидание ± 2σ.
 * Проверяются два последних полных месяца.
 */
function expectation(vals: number[], i: number): number | null {
  if (i >= 15) {
    const recent = vals[i - 1] + vals[i - 2] + vals[i - 3];
    const lastYear = vals[i - 13] + vals[i - 14] + vals[i - 15];
    if (lastYear > 0 && recent > 0) return vals[i - 12] * (recent / lastYear);
  }
  if (i < 4) return null;
  const diffs = vals.slice(Math.max(1, i - 6), i).map((v, k) => v - vals[Math.max(1, i - 6) + k - 1]);
  return vals[i - 1] + mean(diffs);
}

export function detectAnomalies(s: Series, complete: CompleteFn, companyId: string, only?: Set<string>): Anomaly[] {
  const out: Anomaly[] = [];
  for (const key of DETECT) {
    const series = s.get(key);
    if (!series) continue;
    const periods = [...series.keys()].sort().filter((p) => complete(p));
    const vals = periods.map((p) => series.get(p)!);
    for (let i = Math.max(0, periods.length - 2); i < periods.length; i++) {
      if (i < 6) continue;
      const p = periods[i];
      if (only && !only.has(p)) continue;
      const expected = expectation(vals, i);
      if (expected === null) continue;
      // Ошибки того же способа ожидания (сезонного или с приростом) на истории.
      const seasonal = i >= 15;
      const resid: number[] = [];
      for (let t = seasonal ? 15 : 4; t < i; t++) {
        const e = expectation(vals, t);
        if (e !== null) resid.push(vals[t] - e);
      }
      const sigma = Math.max(resid.length >= 3 ? sd(resid) : Math.abs(expected) * 0.08, Math.abs(expected) * 0.05, 1);
      const low = expected - 2 * sigma;
      const high = expected + 2 * sigma;
      const actual = vals[i];
      if (actual >= low && actual <= high) continue;
      const z = Math.abs(actual - expected) / sigma;
      out.push({
        indicator_key: key,
        period: p,
        direction: actual > high ? 'up' : 'down',
        severity: z >= 4 ? 'high' : z >= 3 ? 'medium' : 'low',
        expected_low: r2(low),
        expected_high: r2(high),
        actual,
        expected: r2(expected),
        anomaly_id: uuidFrom(`anomaly:${companyId}:${key}:${p}`),
        detected_at: `${addMonths(p, 1)}-01T06:00:00Z`,
        seen_at: null,
      });
    }
  }
  return out.sort((a, b) => b.period.localeCompare(a.period));
}

const Z80 = 1.2816;

/** Наивный и сезонный наивный прогноз с проверкой скользящим началом; лучший по MAE. */
export function forecastFor(s: Series, complete: CompleteFn, key: IndicatorKey): Forecast | null {
  if (key === 'cash_balance') {
    const flow = forecastFor(s, complete, 'net_cash_flow');
    const bal = s.get('cash_balance');
    if (!flow || !bal) return null;
    let last = bal.get(flow.base_period);
    if (last === undefined) return null;
    const widen = (h: number) => (flow.points[h].high - flow.points[h].value) * Math.sqrt(h + 1);
    return {
      key,
      base_period: flow.base_period,
      method: `derived:${flow.method}`,
      interval_level: flow.interval_level,
      history_months: flow.history_months,
      points: flow.points.map((pt, h) => {
        last = r2((last as number) + pt.value);
        return { period: pt.period, value: last, low: r2(last - widen(h)), high: r2(last + widen(h)) };
      }),
      ...(flow.backtest ? { backtest: { ...flow.backtest, method: `derived:${flow.method}` }, beats_naive: flow.beats_naive } : {}),
    };
  }
  const series = s.get(key);
  if (!series) return null;
  const periods = [...series.keys()].sort().filter((p) => complete(p));
  if (periods.length < 6) return null;
  const values = periods.map((p) => series.get(p)!);
  const base = periods[periods.length - 1];
  const seasonalOk = values.length >= 13;

  const naive = (i: number) => values[i - 1];
  const seasonal = (i: number) => (i >= 12 ? values[i - 12] : values[i - 1]);
  const errs = (f: (i: number) => number) => {
    const e: number[] = [];
    for (let i = Math.max(1, values.length - 6); i < values.length; i++) e.push(Math.abs(values[i] - f(i)));
    return e;
  };
  const maeNaive = mean(errs(naive));
  const maeSeasonal = seasonalOk ? mean(errs(seasonal)) : Infinity;
  const useSeasonal = maeSeasonal < maeNaive;
  const method = useSeasonal ? 'seasonal_naive' : 'naive';
  const mae = useSeasonal ? maeSeasonal : maeNaive;
  const f = useSeasonal ? seasonal : naive;
  const smapeVals: number[] = [];
  for (let i = Math.max(1, values.length - 6); i < values.length; i++) {
    const a = values[i];
    const fc = f(i);
    const den = Math.abs(a) + Math.abs(fc);
    smapeVals.push(den ? (200 * Math.abs(a - fc)) / den : 0);
  }
  const rmse = Math.sqrt(mean(errs(f).map((e) => e * e))) || Math.abs(values[values.length - 1]) * 0.05;
  const points = [1, 2, 3].map((h) => {
    const period = addMonths(base, h);
    const value = useSeasonal ? values[values.length - 12 + h - 1] ?? values[values.length - 1] : values[values.length - 1];
    const w = Z80 * rmse * Math.sqrt(h);
    return { period, value: r2(value), low: r2(value - w), high: r2(value + w) };
  });
  return {
    key,
    base_period: base,
    method,
    interval_level: 0.8,
    history_months: periods.length,
    points,
    backtest: { method, mae: r2(mae), mae_naive: r2(maeNaive), smape: r2(Math.min(200, mean(smapeVals))) },
    beats_naive: mae < maeNaive,
  };
}

