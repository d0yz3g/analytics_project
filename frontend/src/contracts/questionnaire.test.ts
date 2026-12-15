import { describe, expect, it } from 'vitest';
import {
  QUESTIONS,
  countAnswered,
  describeAnswer,
  firstUnansweredStep,
  getQuestion,
  isProfileComplete,
  validateAnswer,
} from './questionnaire';

// Коды из паспорта проекта, раздел 7 — эталон для сверки справочника.
const PASSPORT: Record<string, { kind: 'single' | 'multi'; max: number; codes: string[] }> = {
  q01_customer_type: { kind: 'single', max: 1, codes: ['b2c', 'b2b', 'both'] },
  q02_value_drivers: { kind: 'multi', max: 3, codes: ['price', 'quality', 'speed', 'uniqueness', 'custom', 'service'] },
  q03_channels: { kind: 'multi', max: 6, codes: ['offline', 'site', 'marketplace', 'social', 'partners', 'direct'] },
  q04_relationship: { kind: 'single', max: 1, codes: ['one_time', 'repeat', 'contract'] },
  q05_revenue_model: { kind: 'multi', max: 6, codes: ['sale', 'fees', 'subscription', 'rent', 'commission', 'ads'] },
  q06_key_resources: { kind: 'multi', max: 3, codes: ['staff', 'equipment', 'stock', 'brand_tech', 'capital'] },
  q07_core_activity: { kind: 'single', max: 1, codes: ['production', 'trade', 'services', 'platform'] },
  q08_supplier_dependency: { kind: 'single', max: 1, codes: ['none', 'several', 'one'] },
  q09_top_costs: { kind: 'multi', max: 3, codes: ['purchase', 'payroll', 'rent', 'marketing', 'logistics', 'taxes_other'] },
};

describe('справочник анкеты', () => {
  it('ровно 9 вопросов, по одному на блок, в порядке шагов', () => {
    expect(QUESTIONS).toHaveLength(9);
    expect(QUESTIONS.map((q) => q.step)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9]);
    expect(new Set(QUESTIONS.map((q) => q.block)).size).toBe(9);
  });

  it.each(Object.entries(PASSPORT))('%s совпадает с паспортом', (key, spec) => {
    const q = getQuestion(key as keyof typeof PASSPORT & never);
    expect(q.kind).toBe(spec.kind);
    expect(q.max).toBe(spec.max);
    expect(q.options.map((o) => o.code)).toEqual(spec.codes);
  });
});

describe('validateAnswer', () => {
  const q02 = getQuestion('q02_value_drivers');
  const q01 = getQuestion('q01_customer_type');

  it('null — допустимый явный пропуск', () => {
    expect(validateAnswer(q02, null)).toBeNull();
    expect(validateAnswer(q01, null)).toBeNull();
  });
  it('одиночный выбор принимает только код из списка', () => {
    expect(validateAnswer(q01, 'b2b')).toBeNull();
    expect(validateAnswer(q01, 'b2g')).not.toBeNull();
    expect(validateAnswer(q01, ['b2b'])).not.toBeNull();
  });
  it('множественный выбор соблюдает предел и запрещает пустой массив и повторы', () => {
    expect(validateAnswer(q02, ['price', 'speed', 'quality'])).toBeNull();
    expect(validateAnswer(q02, ['price', 'speed', 'quality', 'service'])).toMatch(/не больше 3/);
    expect(validateAnswer(q02, [])).not.toBeNull();
    expect(validateAnswer(q02, ['price', 'price'])).not.toBeNull();
    expect(validateAnswer(q02, ['cheap'])).not.toBeNull();
  });
});

describe('прогресс анкеты', () => {
  it('отсутствующий ключ — не отвечено, null — отвечено (пропуск)', () => {
    const a = { q01_customer_type: 'b2c' as const, q02_value_drivers: null };
    expect(countAnswered(a)).toBe(2);
    expect(firstUnansweredStep(a)).toBe(3);
    expect(isProfileComplete(a)).toBe(false);
  });
  it('профиль полон, когда все 9 ключей присутствуют, даже со значениями null', () => {
    const all = Object.fromEntries(QUESTIONS.map((q) => [q.key, null]));
    expect(isProfileComplete(all)).toBe(true);
    expect(firstUnansweredStep(all)).toBeNull();
  });
  it('describeAnswer различает «нет ответа» и «затрудняюсь»', () => {
    const q = getQuestion('q03_channels');
    expect(describeAnswer(q, undefined, false)).toBe('Нет ответа');
    expect(describeAnswer(q, null, true)).toBe('Затрудняюсь ответить');
    expect(describeAnswer(q, ['site', 'direct'], true)).toBe('Свой сайт, Прямые продажи');
  });
});
