/**
 * Имитация модуля reporting (Ч9): Report по Diagnosis, шаблонный режим.
 * Каждое число в тексте — из trace (путь во входе diagnosis.… или assessment.…), формат — как у Ч9:
 * «2 223 866 ₸», «2,2 млн ₸», «−16,2 %». Фронтенд эти тексты не переформатирует.
 */
import hypotheses from '@contracts/registries/hypotheses.json';
import type { Currency, Diagnosis, Report } from '../../contracts/generated';
import { ASSESSMENT_LABELS, CASH_TARGET_LABEL, CONFIDENCE_LABELS, DIMENSION_LABELS, FACTOR_LABELS } from '../../contracts/labels';
import { ruNum, uuidFrom } from '../util';

const SYM: Record<Currency, string> = { KZT: '₸', RUB: '₽', USD: '$', EUR: '€' };
const NB = ' ';
const MONTH_PREP = ['январе', 'феврале', 'марте', 'апреле', 'мае', 'июне', 'июле', 'августе', 'сентябре', 'октябре', 'ноябре', 'декабре'];
const MONTH_NOM = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'];
const MONTH_GEN_L = ['январём', 'февралём', 'мартом', 'апрелем', 'маем', 'июнем', 'июлем', 'августом', 'сентябрём', 'октябрём', 'ноябрём', 'декабрём'];

const ym = (p: string) => p.split('-').map(Number) as [number, number];
const inMonth = (p: string) => `${MONTH_PREP[ym(p)[1] - 1]} ${ym(p)[0]}`;
const nomMonth = (p: string) => `${MONTH_NOM[ym(p)[1] - 1]} ${ym(p)[0]}`;
const withMonth = (p: string) => `${MONTH_GEN_L[ym(p)[1] - 1]} ${ym(p)[0]}`;

function moneyFull(v: number, c: Currency) {
  return `${ruNum(Math.abs(v))}${NB}${SYM[c]}`;
}
function moneyShort(v: number, c: Currency) {
  const a = Math.abs(v);
  if (a >= 1e9) return `${ruNum(a / 1e9, 1)}${NB}млрд${NB}${SYM[c]}`;
  if (a >= 1e6) return `${ruNum(a / 1e6, 1)}${NB}млн${NB}${SYM[c]}`;
  return moneyFull(a, c);
}
const pct = (v: number) => `${ruNum(v, 1)}${NB}%`;

const WHAT: Record<Diagnosis['problem_type'], { title: string; subj: string; down: string; up: string }> = {
  sales_drop: { title: 'Почему снизилась выручка', subj: 'выручка', down: 'снизилась', up: 'выросла' },
  profit_drop: { title: 'Почему снизилась прибыль', subj: 'прибыль', down: 'снизилась', up: 'выросла' },
  cash_gap: { title: 'Почему не хватает денег', subj: 'остаток денег', down: 'уменьшился', up: 'вырос' },
  cost_growth: { title: 'Почему выросли расходы', subj: 'операционные расходы', down: 'снизились', up: 'выросли' },
};

const GLOSSARY: Record<Diagnosis['problem_type'], string[]> = {
  sales_drop: ['Объём продаж: сколько единиц продано при прежних ценах.', 'Структура продаж: доля дорогих и дешёвых товаров в продажах.'],
  profit_drop: ['Прибыль: выручка минус себестоимость, операционные расходы и налоги.'],
  cash_gap: ['Крупные платежи: покупка оборудования, кредиты, выплаты собственнику.'],
  cost_growth: ['Рост статей: часть роста расходов, которую не объясняет объём продаж.'],
};

interface Trace {
  fact_id: string;
  source: string;
  value: number;
  kind: 'money' | 'pct' | 'count' | 'year' | 'number' | 'text_number';
  displays: string[];
  used_in: string[];
}

export function buildReport(d: Diagnosis, currency: Currency, mode: 'template' | 'llm', profileCard: string | null): Report {
  const trace: Trace[] = [];
  const fact = (fact_id: string, source: string, value: number, kind: Trace['kind'], display: string, usedIn: string) => {
    const t = trace.find((x) => x.fact_id === fact_id);
    if (t) {
      if (!t.displays.includes(display)) t.displays.push(display);
      if (!t.used_in.includes(usedIn)) t.used_in.push(usedIn);
    } else trace.push({ fact_id, source, value, kind, displays: [display], used_in: [usedIn] });
    return display;
  };
  const w = WHAT[d.problem_type];
  const h = d.headline;
  const a = d.assessment;

  // Итог
  fact('f_year', 'diagnosis.period', ym(d.period)[0], 'year', String(ym(d.period)[0]), 'summary');
  const changeShort = fact('f_change_abs', 'diagnosis.headline.change_abs', h.change_abs, 'money', moneyShort(h.change_abs, currency), 'summary');
  const changePct = h.change_pct === null ? null : fact('f_change_pct', 'diagnosis.headline.change_pct', h.change_pct, 'pct', pct(h.change_pct), 'summary');
  let summary = `В ${inMonth(d.period)} ${w.subj} ${h.change_abs < 0 ? w.down : w.up} на ${changeShort}${changePct ? ` (${changePct})` : ''} по сравнению с ${withMonth(d.baseline_period)}.`;
  const summaryFacts = ['f_year', 'f_change_abs', ...(changePct ? ['f_change_pct'] : [])];
  // v1.2.4, R4/R19: в cash_gap главная величина для владельца — decomposition_target.
  if (d.problem_type === 'cash_gap') {
    const t = fact('f_target', 'diagnosis.decomposition_target', d.decomposition_target, 'money', moneyShort(d.decomposition_target, currency), 'summary');
    summary = `В ${inMonth(d.period)} денег ${d.decomposition_target < 0 ? 'меньше' : 'больше'} ожидаемого на ${t}. ` + summary;
    summaryFacts.push('f_target');
  }
  if (a) summary += ` ${ASSESSMENT_LABELS[a.status]}.`;
  const main = [...d.decomposition].sort((x, y) => Math.abs(y.contribution_abs) - Math.abs(x.contribution_abs))[0];
  if (main && main.contribution_pct !== null) {
    const i = d.decomposition.indexOf(main);
    summary += ` Главный фактор — «${FACTOR_LABELS[main.factor].toLowerCase()}»: на него приходится ${fact(`f_dec${i}_pct`, `diagnosis.decomposition[${i}].contribution_pct`, main.contribution_pct, 'pct', pct(main.contribution_pct), 'summary')} изменения.`;
    summaryFacts.push(`f_dec${i}_pct`);
  }
  const hs0 = d.hot_spots[0];
  if (hs0) {
    summary += ` Сильнее всего изменение заметно в разрезе «${DIMENSION_LABELS[hs0.dimension].toLowerCase()}»: «${hs0.member}» — ${fact('f_hs0', 'diagnosis.hot_spots[0].contribution_abs', hs0.contribution_abs, 'money', moneyShort(hs0.contribution_abs, currency), 'summary')}.`;
    summaryFacts.push('f_hs0');
  }
  if (summary.length > 800) summary = summary.slice(0, 797) + '…';

  const key_numbers: Report['key_numbers'] = [];
  if (a) {
    key_numbers.push({ id: 'kn_base', label_ru: `Было (${nomMonth(d.baseline_period).toLowerCase()})`, value: a.headline_baseline_value, unit: 'money', display_ru: fact('f_base', 'assessment.headline_baseline_value', a.headline_baseline_value, 'money', moneyFull(a.headline_baseline_value, currency), 'kn_base'), fact_id: 'f_base' });
    key_numbers.push({ id: 'kn_value', label_ru: `Стало (${nomMonth(d.period).toLowerCase()})`, value: a.headline_value, unit: 'money', display_ru: fact('f_value', 'assessment.headline_value', a.headline_value, 'money', (a.headline_value < 0 ? '−' : '') + moneyFull(a.headline_value, currency), 'kn_value'), fact_id: 'f_value' });
  }
  if (d.problem_type === 'cash_gap')
    key_numbers.push({ id: 'kn_target', label_ru: CASH_TARGET_LABEL, value: d.decomposition_target, unit: 'money', display_ru: fact('f_target', 'diagnosis.decomposition_target', d.decomposition_target, 'money', `${d.decomposition_target < 0 ? '−' : '+'}${moneyFull(d.decomposition_target, currency)}`, 'kn_target'), fact_id: 'f_target' });
  key_numbers.push({ id: 'kn_change', label_ru: 'Изменение', value: h.change_abs, unit: 'money', display_ru: fact('f_change_abs', 'diagnosis.headline.change_abs', h.change_abs, 'money', `${h.change_abs < 0 ? '−' : '+'}${moneyFull(h.change_abs, currency)}`, 'kn_change'), fact_id: 'f_change_abs' });
  if (h.change_pct !== null) key_numbers.push({ id: 'kn_change_pct', label_ru: 'Изменение, %', value: h.change_pct, unit: 'pct', display_ru: fact('f_change_pct', 'diagnosis.headline.change_pct', h.change_pct, 'pct', pct(h.change_pct), 'kn_change_pct'), fact_id: 'f_change_pct' });

  // Разделы
  const sections: Report['sections'] = [];
  const decParts = d.decomposition
    .map((x, i) => ({ x, i }))
    .filter(({ x }) => Math.abs(x.contribution_abs) >= 0.5)
    .map(({ x, i }) => {
      const m = fact(`f_dec${i}`, `diagnosis.decomposition[${i}].contribution_abs`, x.contribution_abs, 'money', moneyFull(x.contribution_abs, currency), 'p_breakdown');
      const p = x.contribution_pct === null ? '' : ` (${fact(`f_dec${i}_pct`, `diagnosis.decomposition[${i}].contribution_pct`, x.contribution_pct, 'pct', pct(x.contribution_pct), 'p_breakdown')} изменения)`;
      return `${FACTOR_LABELS[x.factor]}: ${x.contribution_abs < 0 ? 'минус' : 'плюс'} ${m}${p}.`;
    });
  if (decParts.length)
    sections.push({ id: 's_breakdown', kind: 'breakdown', title_ru: 'Из чего сложилось', paragraphs: [{ id: 'p_breakdown', text_ru: decParts.join(' '), fact_ids: trace.filter((t) => t.used_in.includes('p_breakdown')).map((t) => t.fact_id) }] });
  if (d.hot_spots.length) {
    const paras = d.hot_spots.slice(0, 6).map((hs, i) => {
      const id = `p_hot${i}`;
      const m = fact(`f_hs${i}`, `diagnosis.hot_spots[${i}].contribution_abs`, hs.contribution_abs, 'money', moneyShort(hs.contribution_abs, currency), id);
      const sh = fact(`f_hs${i}_share`, `diagnosis.hot_spots[${i}].share_pct`, hs.share_pct, 'pct', pct(hs.share_pct), id);
      const verb = hs.measure === 'unpaid' ? 'недополучено' : hs.contribution_abs < 0 ? 'меньше на' : 'больше на';
      return { id, text_ru: `${DIMENSION_LABELS[hs.dimension]} «${hs.member}»: ${verb} ${m} (${sh} изменения в разрезе).`, fact_ids: [`f_hs${i}`, `f_hs${i}_share`] };
    });
    sections.push({ id: 's_hot', kind: 'hot_spots', title_ru: 'Где именно', paragraphs: paras });
  }
  if (d.data_quality.notes.length || d.data_quality.rows_dropped)
    sections.push({
      id: 's_data',
      kind: 'data_notes',
      title_ru: 'О данных',
      paragraphs: [
        { id: 'p_rows', text_ru: `В расчёте ${fact('f_rows_used', 'diagnosis.data_quality.rows_used', d.data_quality.rows_used, 'count', ruNum(d.data_quality.rows_used), 'p_rows')} строк, отброшено ${fact('f_rows_dropped', 'diagnosis.data_quality.rows_dropped', d.data_quality.rows_dropped, 'count', ruNum(d.data_quality.rows_dropped), 'p_rows')}.`, fact_ids: ['f_rows_used', 'f_rows_dropped'] },
        ...d.data_quality.notes.map((n, i) => ({ id: `p_note${i}`, text_ru: n, fact_ids: [] })),
      ],
    });
  if (!sections.length) sections.push({ id: 's_conclusion', kind: 'conclusion', title_ru: 'Вывод', paragraphs: [{ id: 'p_conclusion', text_ru: summary, fact_ids: summaryFacts }] });

  const reg = hypotheses.hypotheses as { code: string; title_ru: string; check_ru: string }[];
  const hyps: Report['hypotheses'] = d.hypotheses.map((x, i) => {
    const r = reg.find((y) => y.code === x.code);
    const member = x.text_ru.match(/«(.+?)»/)?.[1] ?? null;
    return {
      code: x.code,
      title_ru: r?.title_ru ?? 'Гипотеза',
      text_ru: x.text_ru,
      member,
      evidence_ru: x.evidence,
      confidence: x.confidence,
      confidence_ru: CONFIDENCE_LABELS[x.confidence],
      confidence_hint_ru: x.confidence === 'high' ? 'Несколько доводов из данных указывают на эту причину' : x.confidence === 'medium' ? 'Есть доводы из данных, но их стоит проверить' : 'Доводов мало: проверьте в первую очередь другие гипотезы',
      checks_ru: r ? [r.check_ru] : [],
      fact_ids: [],
      source: `h${i}`,
    };
  });
  const checks: Report['checks'] = hyps.flatMap((x) => x.checks_ru.map((c) => ({ text_ru: c, hypothesis_code: x.code, fact_ids: [] })));
  if (!checks.length) checks.push({ text_ru: 'Сверить данные за оба месяца с первичными документами.', hypothesis_code: null, fact_ids: [] });

  const charts: Report['charts'] = [];
  if (a)
    charts.push({
      id: 'ch_before_after',
      kind: 'bar',
      title_ru: `${w.subj.charAt(0).toUpperCase() + w.subj.slice(1)}: было и стало`,
      unit: 'money',
      currency,
      points: [
        { label_ru: nomMonth(d.baseline_period), value: a.headline_baseline_value, fact_id: 'f_base' },
        { label_ru: nomMonth(d.period), value: a.headline_value, fact_id: 'f_value' },
      ],
    });
  const wf = d.decomposition.map((x, i) => ({ x, i })).filter(({ x }) => Math.abs(x.contribution_abs) >= 0.5);
  if (wf.length)
    charts.push({
      id: 'ch_waterfall',
      kind: 'waterfall',
      title_ru: 'Из чего сложилось изменение',
      unit: 'money',
      currency,
      points: wf.map(({ x, i }) => {
        fact(`f_dec${i}`, `diagnosis.decomposition[${i}].contribution_abs`, x.contribution_abs, 'money', moneyFull(x.contribution_abs, currency), 'ch_waterfall');
        return { label_ru: FACTOR_LABELS[x.factor], value: x.contribution_abs, fact_id: `f_dec${i}` };
      }),
    });

  return {
    schema_version: '1.0',
    report_id: uuidFrom(`report:${d.diagnosis_id}`),
    diagnosis_id: d.diagnosis_id,
    problem_type: d.problem_type,
    period: d.period,
    baseline_period: d.baseline_period,
    baseline_kind: d.baseline_kind,
    currency,
    generator: { mode, version: 'mock-reporting-1.0', used_assessment: !!a },
    title_ru: `${w.title} в ${inMonth(d.period)}`,
    summary_ru: summary,
    summary_fact_ids: summaryFacts,
    status: a ? { code: a.status, label_ru: ASSESSMENT_LABELS[a.status], severity: a.severity } : null,
    key_numbers,
    sections,
    hypotheses: hyps,
    checks,
    charts,
    glossary: GLOSSARY[d.problem_type],
    disclaimer_ru: 'Гипотеза — это возможная причина с доводами из данных, а не установленный факт.',
    profile_card: profileCard,
    trace,
    verification: { ok: true, numbers_total: trace.length, numbers_verified: trace.length, unverified: [] },
    created_at: new Date().toISOString(),
  } satisfies Report;
}

