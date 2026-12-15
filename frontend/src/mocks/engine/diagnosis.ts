/**
 * Имитация модуля diagnosis для периодов, по которым нет эталона Ч8.
 * Разложение по R4 (сумма факторов = decomposition_target), разрезы и measure по R17,
 * коды гипотез из registries/hypotheses.json (R5), assessment по R19.
 */
import hypotheses from '@contracts/registries/hypotheses.json';
import type { Assessment, BaselineKind, Diagnosis, ProblemType } from '../../contracts/generated';
import type { CompanyData } from '../model';
import { addMonths, mean, r2, r4, ruNum, sd, sum } from '../util';
import type { Series } from './indicators';

interface HypSpec {
  code: string;
  problem_type: ProblemType;
  text_ru: string;
}
const HYP = hypotheses.hypotheses as HypSpec[];

function hyp(code: string, member: string | null, evidence: string[], confidence: 'low' | 'medium' | 'high'): Diagnosis['hypotheses'][number] {
  const h = HYP.find((x) => x.code === code)!;
  return { code, text_ru: h.text_ru.replace('{member}', member ?? ''), evidence: evidence.length ? (evidence as [string, ...string[]]) : ['Нет доводов'], confidence };
}

export class DiagnosisError extends Error {}

type HotSpot = Diagnosis['hot_spots'][number];

function diffs(cur: Record<string, number>, base: Record<string, number>): [string, number, number, number][] {
  const keys = new Set([...Object.keys(cur), ...Object.keys(base)]);
  return [...keys].map((k) => [k, (cur[k] ?? 0) - (base[k] ?? 0), cur[k] ?? 0, base[k] ?? 0] as [string, number, number, number]);
}

function pctStr(a: number, b: number): string {
  return b ? `${a >= b ? '+' : '−'}${ruNum(Math.abs(((a - b) / Math.abs(b)) * 100), 1)} %` : '—';
}

export function buildDiagnosis(
  d: CompanyData,
  s: Series,
  req: { problem_type: ProblemType; period: string; baseline_kind: BaselineKind; anomaly_id?: string | null },
  ids: { diagnosis_id: string; profile_version: number | null; created_at: string; rows_dropped: number },
): Diagnosis {
  const { problem_type: type, period } = req;
  const baseline = addMonths(period, req.baseline_kind === 'prev_period' ? -1 : -12);
  const metric = type === 'sales_drop' ? 'revenue' : type === 'profit_drop' ? 'profit' : type === 'cost_growth' ? 'opex' : 'cash_balance';
  const series = s.get(metric);
  const v1 = series?.get(period);
  const v0 = series?.get(baseline);
  if (v1 === undefined || v0 === undefined) throw new DiagnosisError(`Нет данных за ${v1 === undefined ? period : baseline} для показателя ${metric}`);

  const change = r2(v1 - v0);
  const headline = { metric, change_abs: change, change_pct: v0 === 0 ? null : r2((change / Math.abs(v0)) * 100) } as Diagnosis['headline'];
  let decomposition: Diagnosis['decomposition'] = [];
  let target = change;
  const hot: HotSpot[] = [];
  const detail: Assessment['hot_spots_detail'] = [];
  const hyps: Diagnosis['hypotheses'] = [];
  const notes: string[] = [];
  const pushHot = (dimension: HotSpot['dimension'], measure: HotSpot['measure'], rows: [string, number, number, number][], base: number, worse: (x: number) => boolean, n = 3) => {
    for (const [member, delta, value, baseline_value] of rows.filter((r) => worse(r[1])).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])).slice(0, n)) {
      hot.push({ dimension, member, contribution_abs: r2(delta), share_pct: base ? r2((delta / base) * 100) : 0, measure });
      detail.push({ dimension, member, value: r2(value), baseline_value: r2(baseline_value) });
    }
  };

  const sm1 = d.sales[period];
  const sm0 = d.sales[baseline];
  const mm1 = d.money[period];
  const mm0 = d.money[baseline];

  if (type === 'sales_drop') {
    if (!sm1 || !sm0) throw new DiagnosisError('Нет продаж за выбранные месяцы');
    const p0 = sm0.units ? sm0.revenue / sm0.units : 0;
    const volume = (sm1.units - sm0.units) * p0;
    let price = 0;
    for (const [name, x1] of Object.entries(sm1.products)) {
      const x0 = sm0.products[name];
      if (x0 && x0.qty && x1.qty) price += x1.qty * (x1.rev / x1.qty - x0.rev / x0.qty);
    }
    const mix = change - volume - price;
    decomposition = [
      { factor: 'volume', contribution_abs: r2(volume), contribution_pct: null },
      { factor: 'avg_check', contribution_abs: r2(price), contribution_pct: null },
      { factor: 'mix', contribution_abs: r2(change - r2(volume) - r2(price)), contribution_pct: null },
    ];
    const worse = (x: number) => (change < 0 ? x < 0 : x > 0);
    pushHot('product', 'revenue', diffs(Object.fromEntries(Object.entries(sm1.products).map(([k, v]) => [k, v.rev])), Object.fromEntries(Object.entries(sm0.products).map(([k, v]) => [k, v.rev]))), change, worse);
    if (sm1.channels && sm0.channels) pushHot('channel', 'revenue', diffs(sm1.channels, sm0.channels), change, worse, 2);
    else notes.push('Разрез «channel» не построен: в продажах нет столбца «Канал»');
    if (sm1.customers && sm0.customers) pushHot('customer', 'revenue', diffs(sm1.customers, sm0.customers), change, worse, 3);
    else notes.push('Разрез «customer» не построен: в продажах нет столбца «Клиент»');
    const dom = [...decomposition].sort((a, b) => Math.abs(b.contribution_abs) - Math.abs(a.contribution_abs))[0];
    if (dom.factor === 'volume') hyps.push(hyp('h_sales_drop_demand_volume', null, [`Продано единиц: ${ruNum(sm0.units)} → ${ruNum(sm1.units)} (${pctStr(sm1.units, sm0.units)})`], 'medium'));
    if (dom.factor === 'mix') hyps.push(hyp('h_sales_drop_premium_shift', null, [`Вклад структуры продаж: ${ruNum(mix)}`], 'medium'));
    if (dom.factor === 'avg_check') hyps.push(hyp('h_sales_drop_price_cut', null, [`Ценовой эффект: ${ruNum(price)}`], 'medium'));
    const ch = hot.find((h) => h.dimension === 'channel');
    if (ch && Math.abs(ch.share_pct) >= 40) hyps.push(hyp('h_sales_drop_channel_drop', ch.member, [`Доля канала «${ch.member}» в изменении: ${ruNum(ch.share_pct, 1)} %`], Math.abs(ch.share_pct) >= 70 ? 'high' : 'medium'));
    const pr = hot.find((h) => h.dimension === 'product');
    if (pr && Math.abs(pr.share_pct) >= 25) hyps.push(hyp('h_sales_drop_product_drop', pr.member, [`Доля товара «${pr.member}» в изменении: ${ruNum(pr.share_pct, 1)} %`], 'medium'));
    notes.push('Фактор avg_check: изменение цен за единицу при прежней структуре продаж');
  } else if (type === 'profit_drop') {
    const get = (k: Parameters<Series['get']>[0], p: string) => s.get(k)?.get(p) ?? 0;
    const dR = get('revenue', period) - get('revenue', baseline);
    const dC = get('cogs', period) - get('cogs', baseline);
    const dO = get('opex', period) - get('opex', baseline);
    const dT = get('tax', period) - get('tax', baseline);
    decomposition = [
      { factor: 'revenue', contribution_abs: r2(dR), contribution_pct: null },
      { factor: 'cogs', contribution_abs: r2(-dC), contribution_pct: null },
      { factor: 'opex', contribution_abs: r2(-dO), contribution_pct: null },
      { factor: 'tax', contribution_abs: r2(-dT), contribution_pct: null },
    ];
    if (sm1 && sm0 && sm1.cost !== null && sm0.cost !== null) {
      const gp = (m: typeof sm1) => Object.fromEntries(Object.entries(m.products).map(([k, v]) => [k, v.rev - (v.cost ?? 0)]));
      pushHot('product', 'gross_profit', diffs(gp(sm1), gp(sm0)), change, (x) => x < 0);
    }
    if (mm1 && mm0) {
      const byCp = (m: typeof mm1) => {
        const o: Record<string, number> = {};
        for (const l of m.lines) if (l.direction === 'out' && d.classOf('out', l.category) === 'cogs' && l.counterparty) o[l.counterparty] = (o[l.counterparty] ?? 0) + l.amount;
        return o;
      };
      pushHot('counterparty', 'cost', diffs(byCp(mm1), byCp(mm0)), -dC || 1, (x) => x > 0, 2);
    }
    const dom = [...decomposition].sort((a, b) => a.contribution_abs - b.contribution_abs)[0];
    if (dom.factor === 'cogs') hyps.push(hyp('h_profit_drop_purchase_price_growth', null, [`Себестоимость: ${ruNum(get('cogs', baseline))} → ${ruNum(get('cogs', period))}`], 'medium'));
    else if (dom.factor === 'revenue') hyps.push(hyp('h_profit_drop_revenue_decline', null, [`Выручка: ${ruNum(get('revenue', baseline))} → ${ruNum(get('revenue', period))}`], 'medium'));
    else if (dom.factor === 'opex') hyps.push(hyp('h_profit_drop_opex_growth', null, [`Операционные расходы: ${ruNum(get('opex', baseline))} → ${ruNum(get('opex', period))}`], 'medium'));
  } else if (type === 'cost_growth') {
    if (!mm1 || !mm0) throw new DiagnosisError('Нет движения денег за выбранные месяцы');
    const r0 = sm0?.revenue ?? 0;
    const r1v = sm1?.revenue ?? 0;
    const revFactor = r0 > 0 ? v0 * (r1v / r0 - 1) : 0;
    decomposition = [
      { factor: 'category_growth', contribution_abs: r2(change - r2(revFactor)), contribution_pct: null },
      { factor: 'revenue', contribution_abs: r2(revFactor), contribution_pct: null },
    ];
    const byCat = (m: typeof mm1, key: 'category' | 'counterparty') => {
      const o: Record<string, number> = {};
      for (const l of m.lines) if (l.direction === 'out' && d.classOf('out', l.category) === 'opex') {
        const k = key === 'category' ? l.category : l.counterparty;
        if (k) o[k] = (o[k] ?? 0) + l.amount;
      }
      return o;
    };
    pushHot('category', 'cost', diffs(byCat(mm1, 'category'), byCat(mm0, 'category')), change || 1, (x) => x > 0);
    pushHot('counterparty', 'cost', diffs(byCat(mm1, 'counterparty'), byCat(mm0, 'counterparty')), change || 1, (x) => x > 0, 2);
    const cat = hot.find((h) => h.dimension === 'category');
    if (cat) hyps.push(hyp('h_cost_growth_category_spike', cat.member, [`Статья «${cat.member}»: рост на ${ruNum(cat.contribution_abs)}`], Math.abs(cat.share_pct) >= 50 ? 'high' : 'medium'));
    if (Math.abs(revFactor) > Math.abs(change) * 0.6) hyps.push(hyp('h_cost_growth_volume_growth', null, [`Выручка: ${ruNum(r0)} → ${ruNum(r1v)}`], 'medium'));
  } else {
    if (!mm1 || !mm0) throw new DiagnosisError('Нет движения денег за выбранные месяцы');
    const flows = (m: typeof mm1) => {
      let inflow = 0;
      let regular = 0;
      let large = 0;
      for (const l of m.lines) {
        if (l.direction === 'in') inflow += l.amount;
        else if (['capex', 'financing'].includes(d.classOf('out', l.category))) large += l.amount;
        else regular += l.amount;
      }
      return { inflow, regular, large };
    };
    const f1 = flows(mm1);
    const f0 = flows(mm0);
    decomposition = [
      { factor: 'inflow', contribution_abs: r2(f1.inflow - f0.inflow), contribution_pct: null },
      { factor: 'outflow', contribution_abs: r2(-(f1.regular - f0.regular)), contribution_pct: null },
      { factor: 'large_payments', contribution_abs: r2(-(f1.large - f0.large)), contribution_pct: null },
    ];
    target = r2(sum(decomposition.map((x) => x.contribution_abs)));
    notes.push('Разложение cash_gap: отклонение чистого потока месяца от базы (ожидание = база) [упрощение моков]');
    const byCpIn = (m: typeof mm1) => {
      const o: Record<string, number> = {};
      for (const l of m.lines) if (l.direction === 'in' && l.counterparty) o[l.counterparty] = (o[l.counterparty] ?? 0) + l.amount;
      return o;
    };
    pushHot('counterparty', 'inflow', diffs(byCpIn(mm1), byCpIn(mm0)), target || 1, (x) => x < 0, 3);
    const byCat = (m: typeof mm1) => {
      const o: Record<string, number> = {};
      for (const l of m.lines) if (l.direction === 'out') o[l.category] = (o[l.category] ?? 0) + l.amount;
      return o;
    };
    pushHot('category', 'cost', diffs(byCat(mm1), byCat(mm0)), -(target || 1), (x) => x > 0, 3);
    const dom = [...decomposition].sort((a, b) => a.contribution_abs - b.contribution_abs)[0];
    if (dom.factor === 'inflow') hyps.push(hyp('h_cash_gap_inflow_lag', null, [`Поступления: ${ruNum(f0.inflow)} → ${ruNum(f1.inflow)}`], 'medium'));
    if (dom.factor === 'large_payments') hyps.push(hyp('h_cash_gap_large_payments', null, [`Крупные и разовые платежи: ${ruNum(f0.large)} → ${ruNum(f1.large)}`], 'medium'));
    if (dom.factor === 'outflow') hyps.push(hyp('h_cash_gap_outflow_growth', null, [`Обычные выплаты: ${ruNum(f0.regular)} → ${ruNum(f1.regular)}`], 'medium'));
  }

  // Подгоняем округление: сумма вкладов = target (R4а), проценты от target (R4в).
  const diff = r2(target - sum(decomposition.map((x) => x.contribution_abs)));
  if (diff && decomposition.length) decomposition[decomposition.length - 1].contribution_abs = r2(decomposition[decomposition.length - 1].contribution_abs + diff);
  for (const x of decomposition) x.contribution_pct = target === 0 ? null : r2((x.contribution_abs / target) * 100);

  return {
    diagnosis_id: ids.diagnosis_id,
    problem_type: type,
    period,
    baseline_period: baseline,
    baseline_kind: req.baseline_kind,
    trigger: 'manual',
    anomaly_id: req.anomaly_id ?? null,
    profile_version: ids.profile_version,
    headline,
    decomposition,
    decomposition_target: target,
    hot_spots: hot,
    hypotheses: hyps,
    data_quality: { rows_used: (sm1?.rows ?? 0) + (sm0?.rows ?? 0) + (mm1?.rows ?? 0) + (mm0?.rows ?? 0), rows_dropped: ids.rows_dropped, notes },
    assessment: assess(type, series!, baseline, v1, v0, detail),
    summary_ru: null,
    llm_used_fallback: null,
    llm_numbers_verified: null,
    created_at: ids.created_at,
  };
}

/** Оценка значимости (R19): ожидание = база, разброс — по месячным изменениям истории. */
function assess(type: ProblemType, series: Map<string, number>, baseline: string, v1: number, v0: number, detail: Assessment['hot_spots_detail']): Assessment {
  const worse = type === 'cost_growth' ? v1 > v0 : v1 < v0;
  const hist = [...series.keys()].sort().filter((p) => p <= baseline).slice(-13);
  const vals = hist.map((p) => series.get(p)!);
  const changes = vals.slice(1).map((v, i) => v - vals[i]);
  const base = { headline_value: v1, headline_baseline_value: v0, profile_dimensions: [], hot_spots_detail: detail };
  if (!worse) return { status: 'no_deterioration', severity: null, expected: null, ...base };
  if (changes.length < 6) return { status: 'insufficient_history', severity: null, expected: null, ...base };
  const sigma = sd(changes) || Math.abs(mean(vals)) * 0.05 || 1;
  const z = (v1 - v0) / sigma;
  const expected = { expected: v0, sigma: r4(sigma), z: r4(z), method: 'none', scale: 'diff' as const, dev_abs: r2(v1 - v0), dev_pct: v0 === 0 ? null : r4(((v1 - v0) / Math.abs(v0)) * 100) };
  if (Math.abs(z) < 2) return { status: 'not_significant', severity: null, expected, ...base };
  return { status: 'confirmed', severity: Math.abs(z) >= 4 ? 'high' : Math.abs(z) >= 3 ? 'medium' : 'low', expected, ...base };
}

/**
 * Диагностика по рядам показателей (для демо-наборов в периодах без эталона Ч8): разложение по R4
 * из самих показателей реестра. Разрезов (hot_spots) нет — для них нужны строки, а в данных модулей
 * хранятся только показатели. Для sales_drop цена и структура без разреза по товарам не разделяются
 * (mix = 0); для cash_gap крупные платежи не выделяются (нет классов строк) — это указано в data_quality.notes.
 */
export function buildDiagnosisFromSeries(
  s: Series,
  req: { problem_type: ProblemType; period: string; baseline_kind: BaselineKind; anomaly_id?: string | null },
  ids: { diagnosis_id: string; profile_version: number | null; created_at: string; rows_used: number; rows_dropped: number },
): Diagnosis {
  const { problem_type: type, period } = req;
  const baseline = addMonths(period, req.baseline_kind === 'prev_period' ? -1 : -12);
  const metric = type === 'sales_drop' ? 'revenue' : type === 'profit_drop' ? 'profit' : type === 'cost_growth' ? 'opex' : 'cash_balance';
  const get = (k: Parameters<Series['get']>[0], p: string) => s.get(k)?.get(p);
  const v1 = get(metric, period);
  const v0 = get(metric, baseline);
  if (v1 === undefined || v0 === undefined) throw new DiagnosisError(`Нет значения показателя ${metric} за ${v1 === undefined ? period : baseline}`);
  const need = (k: Parameters<Series['get']>[0]) => {
    const a = get(k, period);
    const b = get(k, baseline);
    if (a === undefined || b === undefined) throw new DiagnosisError(`Нет значения показателя ${k} за один из месяцев`);
    return [a, b] as const;
  };
  const change = r2(v1 - v0);
  const notes: string[] = ['Разложение посчитано по показателям реестра; разрезы по товарам, клиентам и статьям не строились [мок фронтенда]'];
  const hyps: Diagnosis['hypotheses'] = [];
  let decomposition: Diagnosis['decomposition'];
  let target = change;
  if (type === 'sales_drop') {
    const [u1, u0] = need('units_sold');
    const p0 = u0 ? v0 / u0 : 0;
    const volume = r2((u1 - u0) * p0);
    decomposition = [
      { factor: 'volume', contribution_abs: volume, contribution_pct: null },
      { factor: 'avg_check', contribution_abs: r2(change - volume), contribution_pct: null },
      { factor: 'mix', contribution_abs: 0, contribution_pct: null },
    ];
    notes.push('Без разреза по товарам цена и структура продаж не разделяются: фактор mix = 0');
    hyps.push(
      Math.abs(volume) >= Math.abs(change - volume)
        ? hyp('h_sales_drop_demand_volume', null, [`Продано единиц: ${ruNum(u0)} → ${ruNum(u1)} (${pctStr(u1, u0)})`], 'medium')
        : hyp('h_sales_drop_price_cut', null, [`Выручка на единицу: ${ruNum(p0)} → ${ruNum(u1 ? v1 / u1 : 0)}`], 'low'),
    );
  } else if (type === 'profit_drop') {
    const [r1v, r0] = need('revenue');
    const [c1, c0] = need('cogs');
    const [o1, o0] = need('opex');
    const [t1, t0] = need('tax');
    decomposition = [
      { factor: 'revenue', contribution_abs: r2(r1v - r0), contribution_pct: null },
      { factor: 'cogs', contribution_abs: r2(-(c1 - c0)), contribution_pct: null },
      { factor: 'opex', contribution_abs: r2(-(o1 - o0)), contribution_pct: null },
      { factor: 'tax', contribution_abs: r2(-(t1 - t0)), contribution_pct: null },
    ];
    const dom = [...decomposition].sort((a, b) => a.contribution_abs - b.contribution_abs)[0];
    if (dom.factor === 'cogs') hyps.push(hyp('h_profit_drop_purchase_price_growth', null, [`Себестоимость: ${ruNum(c0)} → ${ruNum(c1)}`], 'medium'));
    if (dom.factor === 'revenue') hyps.push(hyp('h_profit_drop_revenue_decline', null, [`Выручка: ${ruNum(r0)} → ${ruNum(r1v)}`], 'medium'));
    if (dom.factor === 'opex') hyps.push(hyp('h_profit_drop_opex_growth', null, [`Операционные расходы: ${ruNum(o0)} → ${ruNum(o1)}`], 'medium'));
  } else if (type === 'cost_growth') {
    const [r1v, r0] = need('revenue');
    const revFactor = r0 > 0 ? r2(v0 * (r1v / r0 - 1)) : 0;
    decomposition = [
      { factor: 'category_growth', contribution_abs: r2(change - revFactor), contribution_pct: null },
      { factor: 'revenue', contribution_abs: revFactor, contribution_pct: null },
    ];
    if (Math.abs(revFactor) > Math.abs(change) * 0.6) hyps.push(hyp('h_cost_growth_volume_growth', null, [`Выручка: ${ruNum(r0)} → ${ruNum(r1v)}`], 'medium'));
  } else {
    const [i1, i0] = need('cash_in');
    const [o1, o0] = need('cash_out');
    decomposition = [
      { factor: 'inflow', contribution_abs: r2(i1 - i0), contribution_pct: null },
      { factor: 'outflow', contribution_abs: r2(-(o1 - o0)), contribution_pct: null },
      { factor: 'large_payments', contribution_abs: 0, contribution_pct: null },
    ];
    target = r2(i1 - i0 - (o1 - o0));
    notes.push('cash_gap: отклонение чистого потока месяца от базы; крупные платежи без классов строк не выделяются');
    hyps.push(
      i1 - i0 < -(o1 - o0)
        ? hyp('h_cash_gap_inflow_lag', null, [`Поступления: ${ruNum(i0)} → ${ruNum(i1)}`], 'medium')
        : hyp('h_cash_gap_outflow_growth', null, [`Выплаты: ${ruNum(o0)} → ${ruNum(o1)}`], 'medium'),
    );
  }
  const diff = r2(target - sum(decomposition.map((x) => x.contribution_abs)));
  if (diff) decomposition[0].contribution_abs = r2(decomposition[0].contribution_abs + diff);
  for (const x of decomposition) x.contribution_pct = target === 0 ? null : r2((x.contribution_abs / target) * 100);
  return {
    diagnosis_id: ids.diagnosis_id,
    problem_type: type,
    period,
    baseline_period: baseline,
    baseline_kind: req.baseline_kind,
    trigger: 'manual',
    anomaly_id: req.anomaly_id ?? null,
    profile_version: ids.profile_version,
    headline: { metric, change_abs: change, change_pct: v0 === 0 ? null : r2((change / Math.abs(v0)) * 100) } as Diagnosis['headline'],
    decomposition,
    decomposition_target: target,
    hot_spots: [],
    hypotheses: hyps,
    data_quality: { rows_used: ids.rows_used, rows_dropped: ids.rows_dropped, notes },
    assessment: assess(type, s.get(metric)!, baseline, v1, v0, []),
    summary_ru: null,
    llm_used_fallback: null,
    llm_numbers_verified: null,
    created_at: ids.created_at,
  };
}
