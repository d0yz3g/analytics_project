/**
 * Имитация модулей wheel и triz. Коды и тексты драйверов — из registries/drivers.json (R22):
 * text_ru = template_ru с подставленным value. Ось без оснований — source = none, score = null,
 * none_reason_ru — чего не хватает. Общего балла колеса нет (решение автора).
 */
import drivers from '@contracts/registries/drivers.json';
import type { Axis, Block, TrizHypothesis, WheelSnapshot } from '../../contracts/generated';
import { QUESTIONS, type ProfileAnswers, type QuestionKey } from '../../contracts/questionnaire';
import { addMonths, mean, r1, ruNum, uuidFrom } from '../util';
import type { Series } from './indicators';

interface DriverSpec {
  code: string;
  block: Block;
  kind: 'data' | 'profile';
  metric: string | null;
  template_ru: string;
}
const REGISTRY = drivers.items as DriverSpec[];

const ORDER: Block[] = [
  'customer_segments',
  'value_propositions',
  'channels',
  'customer_relationships',
  'revenue_streams',
  'key_resources',
  'key_activities',
  'key_partners',
  'cost_structure',
];

const BLOCK_QUESTION: Record<Block, QuestionKey | null> = {
  customer_segments: 'q01_customer_type',
  value_propositions: 'q02_value_drivers',
  channels: 'q03_channels',
  customer_relationships: 'q04_relationship',
  revenue_streams: 'q05_revenue_model',
  key_resources: 'q06_key_resources',
  key_activities: null, // только по данным (схема: source data или none)
  key_partners: 'q08_supplier_dependency',
  cost_structure: 'q09_top_costs',
};

const clamp = (v: number) => Math.max(0, Math.min(10, r1(v)));

/** Балл по анкете: признаки зависимости и концентрации [допущение: правила Ч5 во вход не попали]. */
function profileScore(block: Block, a: ProfileAnswers): number | null {
  const key = BLOCK_QUESTION[block];
  if (!key || !(key in a) || a[key] === null) return null;
  const v = a[key];
  const n = Array.isArray(v) ? v.length : 1;
  switch (block) {
    case 'customer_segments':
      return v === 'both' ? 7 : v === 'b2b' ? 5 : 6;
    case 'value_propositions':
      return clamp(4 + n * 1.5);
    case 'channels':
      return clamp(3 + n * 1.5);
    case 'customer_relationships':
      return v === 'contract' ? 8 : v === 'repeat' ? 7 : 4;
    case 'revenue_streams':
      return clamp(4 + n * 1.5);
    case 'key_resources':
      return clamp(8 - n);
    case 'key_partners':
      return v === 'none' ? 8 : v === 'several' ? 6 : 3;
    case 'cost_structure':
      return clamp(7 - n * 0.5);
    default:
      return null;
  }
}

function answerLabels(key: QuestionKey, a: ProfileAnswers): string {
  const q = QUESTIONS.find((x) => x.key === key)!;
  const v = a[key];
  const codes = Array.isArray(v) ? v : [v];
  return codes.map((c) => q.options.find((o) => o.code === c)?.label.toLowerCase() ?? String(c)).join(', ');
}

function profileDriver(block: Block, a: ProfileAnswers): Axis['drivers'][number] {
  const spec = REGISTRY.find((x) => x.block === block && x.kind === 'profile')!;
  const key = BLOCK_QUESTION[block]!;
  return { code: spec.code, text_ru: spec.template_ru.replace('{answer}', answerLabels(key, a)), effect: (profileScore(block, a) ?? 5) >= 5 ? 'up' : 'down', metric: null, value: null };
}

function dataDriver(code: string, value: number, effect: 'up' | 'down'): Axis['drivers'][number] {
  const spec = REGISTRY.find((x) => x.code === code)!;
  const v = r1(value);
  return { code, text_ru: spec.template_ru.replace('{value}', ruNum(v, 1)), effect, metric: spec.metric, value: v };
}

/** Среднее показателя за 3 месяца до периода включительно. */
function avg3(s: Series, key: Parameters<Series['get']>[0], p: string): number | null {
  const m = s.get(key);
  if (!m) return null;
  const vals = [p, addMonths(p, -1), addMonths(p, -2)].map((x) => m.get(x)).filter((x): x is number => x !== undefined);
  return vals.length ? mean(vals) : null;
}

function at(s: Series, key: Parameters<Series['get']>[0], p: string): number | null {
  return s.get(key)?.get(p) ?? null;
}

interface DataAxis {
  score: number;
  drivers: Axis['drivers'];
  dataSays: string;
}

/** Балл оси по данным периода или причина, почему его нет. */
function dataAxis(block: Block, s: Series, p: string): DataAxis | string {
  const yoy = (k: Parameters<Series['get']>[0]) => {
    const a = at(s, k, p);
    const b = at(s, k, addMonths(p, -12));
    return a !== null && b !== null && b !== 0 ? ((a - b) / Math.abs(b)) * 100 : null;
  };
  switch (block) {
    case 'customer_segments': {
      const top = avg3(s, 'top_customer_share_pct', p);
      if (top === null) return 'Недостаточно данных: в продажах нет столбца «Клиент»';
      const top3 = avg3(s, 'top3_customer_share_pct', p) ?? top;
      const score = clamp(10 - Math.max(0, top - 8) / 4.5);
      return {
        score,
        drivers: [dataDriver('d_customer_segments_top_customer_share', top, top > 25 ? 'down' : 'up'), dataDriver('d_customer_segments_top3_customer_share', top3, top3 > 50 ? 'down' : 'up')],
        dataSays: `крупнейший клиент даёт ${ruNum(top, 1)} % выручки`,
      };
    }
    case 'value_propositions': {
      const ay = yoy('avg_check');
      const tp = avg3(s, 'top_product_share_pct', p);
      if (ay === null && tp === null) return 'Недостаточно данных: нужно 13 месяцев продаж';
      const ds: Axis['drivers'] = [];
      let score = 6;
      if (ay !== null) {
        score += ay / 6;
        ds.push(dataDriver('d_value_propositions_avg_check_yoy', ay, ay >= 0 ? 'up' : 'down'));
      }
      if (tp !== null) {
        score -= Math.max(0, tp - 30) / 12;
        ds.push(dataDriver('d_value_propositions_top_product_share', tp, tp > 40 ? 'down' : 'up'));
      }
      return { score: clamp(score), drivers: ds, dataSays: ay !== null ? `средний чек ${ay >= 0 ? 'вырос' : 'снизился'} на ${ruNum(Math.abs(ay), 1)} % за год` : `главный товар даёт ${ruNum(tp!, 1)} % выручки` };
    }
    case 'channels': {
      const top = avg3(s, 'top_channel_share_pct', p);
      if (top === null) return 'Недостаточно данных: в продажах нет столбца «Канал»';
      return { score: clamp(10 - Math.max(0, top - 35) / 6.5), drivers: [dataDriver('d_channels_top_channel_share', top, top > 60 ? 'down' : 'up')], dataSays: `${ruNum(top, 0)} % выручки даёт один канал` };
    }
    case 'customer_relationships': {
      const rep = avg3(s, 'repeat_customer_share_pct', p);
      if (rep === null) return 'Недостаточно данных: в продажах нет столбца «Клиент»';
      return { score: clamp(rep / 9), drivers: [dataDriver('d_customer_relationships_repeat_customer_share', rep, rep >= 40 ? 'up' : 'down')], dataSays: `повторные клиенты — ${ruNum(rep, 0)} % активных` };
    }
    case 'revenue_streams': {
      const ry = yoy('revenue');
      const vol = at(s, 'revenue_volatility_pct', p);
      if (ry === null && vol === null) return 'Недостаточно данных: нужно 6 месяцев продаж';
      const ds: Axis['drivers'] = [];
      let score = 6;
      if (ry !== null) {
        score += ry / 5;
        ds.push(dataDriver('d_revenue_streams_revenue_yoy', ry, ry >= 0 ? 'up' : 'down'));
      }
      if (vol !== null) {
        score -= Math.max(0, vol - 10) / 6;
        ds.push(dataDriver('d_revenue_streams_revenue_volatility', vol, vol > 20 ? 'down' : 'up'));
      }
      return { score: clamp(score), drivers: ds, dataSays: ry !== null ? `выручка ${ry >= 0 ? 'выросла' : 'снизилась'} на ${ruNum(Math.abs(ry), 1)} % за год` : `колебания выручки ${ruNum(vol!, 0)} %` };
    }
    case 'key_resources': {
      const m = at(s, 'months_of_cash', p);
      if (m === null) return 'Недостаточно данных: не задан начальный остаток денег или нет движения денег';
      return { score: clamp(m * 2.5), drivers: [dataDriver('d_key_resources_months_of_cash', m, m >= 2 ? 'up' : 'down')], dataSays: `денег хватит на ${ruNum(m, 1)} мес.` };
    }
    case 'key_activities': {
      const a = at(s, 'cogs_share_pct', p);
      const b = at(s, 'cogs_share_pct', addMonths(p, -12));
      if (a === null || b === null) return 'Недостаточно данных: нет себестоимости за 13 месяцев';
      const pp = a - b;
      return { score: clamp(6.5 - pp / 1.2), drivers: [dataDriver('d_key_activities_cogs_share_yoy', pp, pp <= 0 ? 'up' : 'down')], dataSays: `доля себестоимости изменилась на ${ruNum(pp, 1)} п. п. за год` };
    }
    case 'key_partners': {
      const top = avg3(s, 'top_supplier_share_pct', p);
      if (top === null) return 'Недостаточно данных: нет платежей поставщикам с указанием контрагента';
      return { score: clamp(10 - top / 10), drivers: [dataDriver('d_key_partners_supplier_dependency', top, top > 50 ? 'down' : 'up')], dataSays: `крупнейшему поставщику уходит ${ruNum(top, 0)} % закупок` };
    }
    case 'cost_structure': {
      const pm = avg3(s, 'profit_margin_pct', p);
      if (pm === null) return 'Недостаточно данных: нужны продажи и движение денег';
      const fx = avg3(s, 'fixed_cost_share_pct', p);
      const ds: Axis['drivers'] = [dataDriver('d_cost_structure_profit_margin', pm, pm >= 10 ? 'up' : 'down')];
      if (fx !== null) ds.push(dataDriver('d_cost_structure_fixed_cost_share', fx, fx > 50 ? 'down' : 'up'));
      return { score: clamp(3 + pm / 3 - (fx !== null ? Math.max(0, fx - 50) / 15 : 0)), drivers: ds, dataSays: `прибыль — ${ruNum(pm, 1)} % выручки` };
    }
  }
}

const PROFILE_SAYS: Partial<Record<Block, (a: ProfileAnswers) => string>> = {
  customer_segments: (a) => `Клиенты: ${answerLabels('q01_customer_type', a)}`,
  channels: (a) => `Продаёте через каналы: ${answerLabels('q03_channels', a)}`,
  customer_relationships: (a) => `Клиенты покупают: ${answerLabels('q04_relationship', a)}`,
  key_partners: (a) => `Зависимость от поставщиков: ${answerLabels('q08_supplier_dependency', a)}`,
  value_propositions: (a) => `Вас выбирают за: ${answerLabels('q02_value_drivers', a)}`,
  revenue_streams: (a) => `Источники дохода: ${answerLabels('q05_revenue_model', a)}`,
  key_resources: (a) => `Критично для работы: ${answerLabels('q06_key_resources', a)}`,
  cost_structure: (a) => `Крупнейшие расходы: ${answerLabels('q09_top_costs', a)}`,
};

function axisOf(block: Block, a: ProfileAnswers, data: DataAxis | string | null): Axis {
  const ps = profileScore(block, a);
  const prof = ps === null ? null : profileDriver(block, a);
  if (data === null || typeof data === 'string') {
    if (ps !== null && block !== 'key_activities')
      return { block, score: ps, source: 'profile', data_score: null, profile_score: ps, drivers: [prof!], mismatch: null, none_reason_ru: null };
    return {
      block,
      score: null,
      source: 'none',
      data_score: null,
      profile_score: null,
      drivers: [],
      mismatch: null,
      none_reason_ru: typeof data === 'string' ? data : block === 'key_activities' ? 'Оценивается только по данным: загрузите продажи с себестоимостью' : 'Ответ в анкете: «Затрудняюсь ответить»',
    };
  }
  if (ps === null) return { block, score: data.score, source: 'data', data_score: data.score, profile_score: null, drivers: data.drivers, mismatch: null, none_reason_ru: null };
  const mismatch = Math.abs(data.score - ps) >= 3 ? { profile_says: PROFILE_SAYS[block]!(a), data_says: data.dataSays.charAt(0).toUpperCase() + data.dataSays.slice(1) } : null;
  return { block, score: data.score, source: 'both', data_score: data.score, profile_score: ps, drivers: [...data.drivers, prof!], mismatch, none_reason_ru: null };
}

export function preliminarySnapshot(companyId: string, a: ProfileAnswers, profileVersion: number, createdAt: string): WheelSnapshot {
  return {
    snapshot_id: uuidFrom(`wheel:${companyId}:pre:${profileVersion}`),
    company_id: companyId,
    period: null,
    kind: 'preliminary',
    profile_version: profileVersion,
    axes: ORDER.map((b) => axisOf(b, a, null)),
    created_at: createdAt,
  };
}

export function fullSnapshot(companyId: string, s: Series, p: string, a: ProfileAnswers, profileVersion: number): WheelSnapshot {
  return {
    snapshot_id: uuidFrom(`wheel:${companyId}:${p}:${profileVersion}`),
    company_id: companyId,
    period: p,
    kind: 'full',
    profile_version: profileVersion,
    axes: ORDER.map((b) => axisOf(b, a, dataAxis(b, s, p))),
    created_at: `${addMonths(p, 1)}-01T06:30:00Z`,
  };
}

// ---------- ТРИЗ ----------

const PRINCIPLES: Record<number, string> = {
  1: 'Дробление',
  2: 'Вынесение',
  3: 'Местное качество',
  5: 'Объединение',
  6: 'Универсальность',
  10: 'Предварительное действие',
  13: 'Наоборот',
  15: 'Динамичность',
  20: 'Непрерывность полезного действия',
  23: 'Обратная связь',
  24: 'Посредник',
  25: 'Самообслуживание',
  26: 'Копирование',
  35: 'Изменение параметров',
};

interface PairSpec {
  code: string;
  strong: Block;
  weak: Block;
  principles: number[];
  contradiction: string;
  idea: string;
  check: string;
}

/** Библиотека типовых пар осей [допущение: библиотека модуля triz во вход не попала, пары — по примеру p_value_vs_cost]. */
const PAIRS: PairSpec[] = [
  { code: 'p_value_vs_cost', strong: 'value_propositions', weak: 'cost_structure', principles: [2, 10], contradiction: 'Сильное предложение при слабой структуре издержек: качество держится на дорогих расходах.', idea: 'Вынести часть работ на подрядчика или заранее закупать сырьё большими партиями.', check: 'Сравнить маржу до и после изменения на одном товаре.' },
  { code: 'p_channels_vs_relationships', strong: 'customer_relationships', weak: 'channels', principles: [1, 24], contradiction: 'Клиенты возвращаются, но продажи держатся на одном канале.', idea: 'Раздробить продажи по каналам: перевести часть постоянных клиентов на свой сайт или прямой заказ через посредника-партнёра.', check: 'Посмотреть долю главного канала через 2–3 месяца.' },
  { code: 'p_revenue_vs_resources', strong: 'revenue_streams', weak: 'key_resources', principles: [10, 15], contradiction: 'Выручка растёт, а денег в запасе мало.', idea: 'Ввести предоплату или частичную оплату заранее, сделать график платежей гибким.', check: 'Сравнить запас денег в месяцах до и после.' },
  { code: 'p_segments_vs_relationships', strong: 'customer_relationships', weak: 'customer_segments', principles: [1, 3], contradiction: 'Отношения с клиентами крепкие, но выручка зависит от нескольких крупных клиентов.', idea: 'Выделить предложение для небольших клиентов, чтобы снизить долю крупнейших.', check: 'Посмотреть долю трёх крупнейших клиентов через квартал.' },
  { code: 'p_partners_vs_cost', strong: 'cost_structure', weak: 'key_partners', principles: [5, 26], contradiction: 'Расходы под контролем, но закупки зависят от одного поставщика.', idea: 'Объединить закупки с другими покупателями или найти копию поставщика — второго производителя того же товара.', check: 'Сравнить цены второго поставщика на пробной партии.' },
  { code: 'p_value_vs_channels', strong: 'value_propositions', weak: 'channels', principles: [6, 25], contradiction: 'Товар ценят, но каналов продаж мало.', idea: 'Дать клиентам самим рекомендовать товар (реферальная программа) и использовать один канал для нескольких задач.', check: 'Считать новых клиентов по рекомендациям за 2 месяца.' },
];

export function trizFor(snap: WheelSnapshot, llmDown: boolean): TrizHypothesis[] {
  if (snap.kind !== 'full') return [];
  const score = (b: Block) => snap.axes.find((x) => x.block === b)?.score ?? null;
  const out: TrizHypothesis[] = [];
  for (const pair of PAIRS) {
    const st = score(pair.strong);
    const wk = score(pair.weak);
    if (st === null || wk === null || st < 6 || wk > 5 || st - wk < 2) continue;
    out.push({
      id: uuidFrom(`triz:${snap.snapshot_id}:${pair.code}`),
      snapshot_id: snap.snapshot_id,
      pair_code: pair.code,
      axes: [pair.strong, pair.weak],
      contradiction_ru: pair.contradiction,
      principles: pair.principles.map((n) => ({ number: n, name_ru: PRINCIPLES[n] })),
      idea_ru: pair.idea,
      check_ru: pair.check,
      confidence: st - wk >= 4 ? 'medium' : 'low',
      llm_used_fallback: llmDown,
      llm_numbers_verified: true,
      created_at: snap.created_at,
    });
    if (out.length >= 3) break;
  }
  return out;
}

