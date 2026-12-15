/**
 * Приёмка контрактов: все ответы мок-API проходят схемы v1.2.4 (Ajv 2020, как у координатора),
 * таблица путей совпадает с разделом 11 паспорта, каждый путь вызван хотя бы раз.
 * Демо-наборы — настоящие выходы модулей (mock_data_v1.2.3): API отдаёт их без пересчёта.
 * Плюс правила, которые схема не выражает: R1, R2, R4, R6, R9, R10, R13, R20, R21, R22,
 * и изменения v1.2.4: DiagnosisRequest.anomaly_id, ApiError.details.field, порядок GET /wheel/snapshots, amount_not_positive.
 */
import drivers from '@contracts/registries/drivers.json';
import hypothesesRegistry from '@contracts/registries/hypotheses.json';
import { beforeEach, describe, expect, it } from 'vitest';
import type { ColumnMapping, IndicatorKey } from '../contracts/generated';
import { schemaFiles, validate } from '../contracts/validate';
import { DATASETS, loadDataset } from '../mocks/datasets';
import { DEMO_EMAIL, DEMO_PASSWORD, resetDb, setDatasetId } from '../mocks/db';
import { setScenario } from '../mocks/scenario';
import { contractViolations, mockTransport } from '../mocks/server';
import { createClient } from './client';
import { ApiRequestError, type Transport } from './transport';
import { matchRoute, ROUTES } from './routes';

/** Раздел 11 паспорта v1.2.4 — дословно. */
const PASSPORT_SECTION_11 = [
  'POST /auth/register',
  'POST /auth/login',
  'POST /auth/logout',
  'GET /auth/me',
  'DELETE /account',
  'POST /company',
  'GET /company',
  'PATCH /company',
  'GET /profile',
  'PUT /profile/answers',
  'POST /profile/card/generate',
  'PUT /profile/card',
  'GET /profile/versions',
  'GET /profile/versions/{version}',
  'POST /uploads/preview',
  'POST /uploads',
  'GET /uploads',
  'GET /uploads/{upload_id}',
  'DELETE /uploads/{upload_id}',
  'GET /data/coverage',
  'GET /category-map',
  'PUT /category-map',
  'GET /indicators/registry',
  'GET /indicators',
  'GET /forecast',
  'GET /anomalies',
  'POST /anomalies/{anomaly_id}/seen',
  'POST /diagnoses',
  'GET /diagnoses',
  'GET /diagnoses/{diagnosis_id}',
  'GET /diagnoses/{diagnosis_id}/report',
  'GET /wheel/snapshots',
  'GET /wheel/snapshots/latest',
  'GET /wheel/snapshots/{snapshot_id}',
  'GET /wheel/snapshots/{snapshot_id}/triz',
  'GET /health',
];

const hits = new Set<string>();
const counting: Transport = async (req) => {
  const r = matchRoute(req.method, req.path);
  if (r) hits.add(r.route.id);
  return mockTransport(req);
};
const api = createClient(counting);

function csv(name: string, text: string): File {
  return new File([text], name, { type: 'text/csv' });
}

async function poll(id: string) {
  for (let i = 0; i < 5; i++) {
    const r = await api.uploads.get(id);
    if (r.status !== 'processing') return r;
  }
  throw new Error('обработка не завершилась');
}

/** R5: text_ru гипотезы = text_ru реестра, где {member} заменён на любое значение. */
function hypothesisPattern(code: string): RegExp {
  const h = (hypothesesRegistry as unknown as { hypotheses: { code: string; text_ru: string }[] }).hypotheses.find((x) => x.code === code);
  if (!h) throw new Error(`Код гипотезы не из реестра: ${code}`);
  const esc = h.text_ru.split('{member}').map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  return new RegExp(`^${esc.join('.+')}$`);
}

/** Как пришло бы по сети: JSON без −0. */
const wire = <T,>(x: T): T => JSON.parse(JSON.stringify(x));

const KEYS: IndicatorKey[] = ['revenue', 'profit', 'net_cash_flow', 'cash_balance', 'opex', 'avg_check', 'gross_margin_pct', 'active_customers'];

beforeEach(() => {
  setScenario('normal');
  contractViolations.length = 0;
});

describe('схемы и пути', () => {
  it('Ajv загружает все 24 схемы /contracts и принимает примеры', async () => {
    expect(schemaFiles()).toHaveLength(24);
    const examples = import.meta.glob<{ default: unknown }>('@contracts/examples/*.json', { eager: true });
    let checked = 0;
    for (const [path, mod] of Object.entries(examples)) {
      const name = path.split('/').pop()!.replace('.example.json', '');
      const [file, def] = name.split('.');
      const ref = def && file.startsWith('api_') ? `${file}.schema.json#/$defs/${def}` : `${file}.schema.json`;
      expect(validate(ref, mod.default), name).toEqual([]);
      checked++;
    }
    expect(checked).toBeGreaterThanOrEqual(37);
  });

  it('типы src/contracts/generated.ts сгенерированы из текущих схем (ручных типов нет)', async () => {
    const { execFileSync } = await import('node:child_process');
    expect(execFileSync('node', ['scripts/gen-contract-types.mjs', '--check'], { encoding: 'utf8' })).toMatch(/актуален/);
  });

  it('таблица путей совпадает с разделом 11 паспорта', () => {
    expect(ROUTES.map((r) => `${r.method} ${r.path}`).sort()).toEqual([...PASSPORT_SECTION_11].sort());
  });
});

describe.each(DATASETS.map((d) => [d.id] as const))('демо-набор %s: данные модулей без пересчёта, все ответы проходят схемы', (id) => {
  it('мониторинг, колесо, диагностика из отклонения, отчёт', async () => {
    const ds = await loadDataset(id);
    setDatasetId(id);
    resetDb();
    await api.auth.login(DEMO_EMAIL, DEMO_PASSWORD);
    const me = await api.auth.me();
    expect(me.has_company).toBe(true);
    const company = await api.company.get();
    // company_id общий для всех файлов набора.
    expect(company.company_id).toBe(ds.company.company_id);
    for (const x of [ds.profile, ...ds.snapshots, ds.preliminary]) expect(x.company_id).toBe(company.company_id);

    const profile = await api.profile.get();
    expect(profile).toEqual(wire(ds.profile));
    const versions = await api.profile.versions();
    await api.profile.version(versions[versions.length - 1].version);

    const registry = await api.indicators.registry();
    expect(registry).toHaveLength(29);
    const indicators = await api.indicators.list();
    // Показатели Ч7 отдаются как есть.
    expect(indicators).toEqual(wire(ds.indicators));
    // R1: change_abs = value − prev_value; change_pct = change_abs / |prev| × 100, null при prev 0/null.
    for (const i of indicators) {
      if (i.prev_value === null) expect(i.change_abs).toBeNull();
      else expect(i.change_abs).toBeCloseTo(i.value - i.prev_value, 1);
      if (i.prev_value !== null && i.prev_value !== 0) expect(i.change_pct).toBeCloseTo(((i.value - i.prev_value) / Math.abs(i.prev_value)) * 100, 0);
    }
    const coverage = await api.data.coverage();
    expect(coverage.history_months).toBe(34);
    await api.categoryMap.get();
    const uploads = await api.uploads.list();
    expect(uploads).toHaveLength(ds.uploads.length);

    const anomalies = await api.anomalies.list();
    expect(anomalies).toHaveLength(ds.anomalies.length);
    for (const a of anomalies) {
      expect(a.anomaly_id).toBeTruthy();
      // R2
      expect(a.expected_low).toBeLessThanOrEqual(a.expected_high);
      expect(a.direction).toBe(a.actual > a.expected_high ? 'up' : 'down');
      if (a.expected !== undefined) expect(a.expected_low <= a.expected && a.expected <= a.expected_high).toBe(true);
    }
    if (anomalies[0]) await api.anomalies.seen(anomalies[0].anomaly_id!);

    for (const key of KEYS) {
      try {
        const f = await api.forecast.get(key);
        const own = ds.forecasts.find((x) => x.key === key);
        if (own) expect(f).toEqual(wire(own));
        // R10
        for (const p of f.points) expect(p.low <= p.value && p.value <= p.high).toBe(true);
        if (f.backtest) expect(f.beats_naive).toBe(f.backtest.mae < f.backtest.mae_naive);
      } catch (e) {
        expect((e as ApiRequestError).code).toBe('not_enough_data');
      }
    }

    // Порядок снимков (раздел 11 v1.2.4): полные от новых к старым, предварительный последним.
    const list = await api.wheel.list();
    expect(list).toHaveLength(ds.snapshots.length + 1);
    expect(list.at(-1)!.kind).toBe('preliminary');
    const fullPeriods = list.filter((s) => s.kind === 'full').map((s) => s.period!);
    expect(fullPeriods).toEqual([...fullPeriods].sort().reverse());
    const latest = await api.wheel.latest();
    expect(latest.snapshot_id).toBe(list[0].snapshot_id);
    let withMetric = 0;
    let withNone = 0;
    for (const s of list) {
      const snap = await api.wheel.get(s.snapshot_id);
      const triz = await api.wheel.triz(s.snapshot_id);
      expect(triz.length).toBe(s === list[0] ? 1 : 0);
      for (const ax of snap.axes) {
        // R6, none_reason_ru только при none, R22: код из реестра, ось и metric совпадают.
        if (ax.source === 'data' || ax.source === 'both') expect(ax.score).toBe(ax.data_score);
        if (ax.source === 'profile') expect(ax.score).toBe(ax.profile_score);
        if (ax.source === 'none') {
          expect(ax.none_reason_ru).toBeTruthy();
          withNone++;
        }
        for (const d of ax.drivers) {
          const reg = drivers.items.find((x) => x.code === d.code);
          expect(reg, d.code).toBeTruthy();
          expect(reg!.block).toBe(ax.block);
          if (d.metric !== undefined && d.metric !== null) {
            expect(d.metric).toBe(reg!.metric);
            withMetric++;
          }
        }
      }
    }
    expect(withMetric).toBeGreaterThan(0);
    expect(withNone).toBeGreaterThan(0);

    // Диагностика Ч8 и отчёт Ч9 из набора.
    const summaries = await api.diagnoses.list();
    // v1.2.5: DiagnosisSummary.decomposition_target отдаётся для всех диагностик и равен Diagnosis.decomposition_target.
    for (const sm of summaries) expect(sm.decomposition_target).toBe(ds.diagnoses.find((d) => d.diagnosis_id === sm.diagnosis_id)!.decomposition_target);
    // R5 (v1.2.5): текст гипотезы = text_ru реестра после подстановки {member}.
    for (const d of ds.diagnoses) for (const h of d.hypotheses) expect(h.text_ru).toMatch(hypothesisPattern(h.code));
    expect(summaries.map((s) => s.diagnosis_id)).toEqual(ds.diagnoses.map((d) => d.diagnosis_id));
    const seeded = await api.diagnoses.get(summaries[0].diagnosis_id);
    expect(seeded).toEqual(wire(ds.diagnoses[0]));
    const report = await api.diagnoses.report(seeded.diagnosis_id);
    expect(report).toEqual(wire(ds.reports[0]));
    expect(report.verification.ok).toBe(true);

    // Запуск из отклонения (v1.2.4): anomaly_id попадает в Diagnosis, trigger = manual.
    const ref = ds.diagnoses[0];
    const anomaly = anomalies.find((a) => a.period === ref.period) ?? anomalies[0];
    const fromAnomaly = await api.diagnoses.create({ problem_type: ref.problem_type, period: anomaly.period, baseline_kind: ref.baseline_kind, anomaly_id: anomaly.anomaly_id });
    expect(fromAnomaly).toMatchObject({ anomaly_id: anomaly.anomaly_id, trigger: 'manual' });
    if (anomaly.period === ref.period) {
      expect(fromAnomaly.headline).toEqual(ref.headline);
      expect((await api.diagnoses.report(fromAnomaly.diagnosis_id)).summary_ru).toBe(ds.reports[0].summary_ru);
    }
    // details.field: неизвестное отклонение и чужой месяц.
    await expect(api.diagnoses.create({ problem_type: ref.problem_type, period: ref.period, anomaly_id: '00000000-0000-4000-8000-0000000000ff' })).rejects.toMatchObject({ code: 'validation_error', field: 'anomaly_id' });
    const other = anomalies.find((a) => a.period !== anomaly.period);
    if (other) await expect(api.diagnoses.create({ problem_type: ref.problem_type, period: anomaly.period, anomaly_id: other.anomaly_id })).rejects.toMatchObject({ code: 'validation_error', field: 'period' });

    // Диагностика вне эталона Ч8 — по рядам показателей набора (R4).
    const to = coverage.sales?.period_to ?? coverage.money!.period_to;
    for (const type of ['sales_drop', 'profit_drop', 'cash_gap', 'cost_growth'] as const) {
      try {
        const d = await api.diagnoses.create({ problem_type: type, period: to, baseline_kind: 'prev_period' });
        expect(d.anomaly_id).toBeNull();
        // R4: сумма вкладов = decomposition_target; для всех, кроме cash_gap, = headline.change_abs.
        const s = d.decomposition.reduce((a, x) => a + x.contribution_abs, 0);
        expect(Math.abs(s - d.decomposition_target)).toBeLessThanOrEqual(0.01 * d.decomposition.length + 0.001);
        if (type !== 'cash_gap') expect(Math.abs(d.decomposition_target - d.headline.change_abs)).toBeLessThanOrEqual(0.005);
        await api.diagnoses.report(d.diagnosis_id);
      } catch (e) {
        expect(['not_enough_data']).toContain((e as ApiRequestError).code);
      }
    }
    await api.health();
    expect(contractViolations).toEqual([]);
  });
});

describe('демо-набор + загрузка сверх данных: engine считает только новый месяц', () => {
  it('неполный ноябрь 2026 добавляется к данным, месяцы набора не пересчитываются', async () => {
    const ds = await loadDataset('coffee');
    setDatasetId('coffee');
    resetDb();
    await api.auth.login(DEMO_EMAIL, DEMO_PASSWORD);
    const file = csv('продажи_ноябрь.csv', 'Дата;Товар;Количество;Сумма\n02.11.2026;Капучино;10;12000\n05.11.2026;Латте;8;10400\n');
    const r = await poll((await api.uploads.create(file, { kind: 'sales', mapping: { date: 'Дата', product: 'Товар', quantity: 'Количество', amount: 'Сумма' } })).upload_id!);
    expect(r.status).toBe('done');
    const list = await api.indicators.list();
    const nov = list.filter((i) => i.period === '2026-11');
    expect(nov.length).toBeGreaterThan(0);
    expect(nov.every((i) => i.period_complete === false)).toBe(true);
    const rev = nov.find((i) => i.key === 'revenue')!;
    expect(rev.prev_value).toBe(ds.indicators.find((i) => i.key === 'revenue' && i.period === '2026-10')!.value);
    expect(list.filter((i) => i.period !== '2026-11')).toEqual(wire(ds.indicators));
    // Снимков за неполный месяц нет; порядок прежний.
    const wl = await api.wheel.list();
    expect(wl.some((s) => s.period === '2026-11')).toBe(false);
    expect((await api.data.coverage()).sales!.period_to).toBe('2026-11');
    expect(contractViolations).toEqual([]);
  });
});

describe('раздел 11 v1.2.5: поведение мока зафиксировано контрактом', () => {
  beforeEach(async () => {
    setDatasetId('coffee');
    resetDb();
    await api.auth.login(DEMO_EMAIL, DEMO_PASSWORD);
  });

  it('ТРИЗ: снимок без гипотез → 200 [] (не 404); неизвестный снимок → 404', async () => {
    const list = await api.wheel.list();
    for (const s of list.slice(1)) expect(await api.wheel.triz(s.snapshot_id)).toEqual([]);
    expect(await api.wheel.triz(list[0].snapshot_id)).toHaveLength(1);
    await expect(api.wheel.triz('00000000-0000-4000-8000-0000000000aa')).rejects.toMatchObject({ status: 404, code: 'not_found' });
  });

  it('anomaly_id другого месяца → 422 validation_error, details.field = "period"; запись не создаётся', async () => {
    const anomalies = await api.anomalies.list();
    const a = anomalies[0];
    const otherMonth = anomalies.find((x) => x.period !== a.period)!.period;
    const before = (await api.diagnoses.list()).length;
    await expect(api.diagnoses.create({ problem_type: 'sales_drop', period: otherMonth, anomaly_id: a.anomaly_id })).rejects.toMatchObject({ status: 422, code: 'validation_error', field: 'period' });
    expect(await api.diagnoses.list()).toHaveLength(before);
    // Тот же месяц — диагностика создаётся и связана с отклонением.
    const ok = await api.diagnoses.create({ problem_type: 'sales_drop', period: a.period, anomaly_id: a.anomaly_id });
    expect(ok).toMatchObject({ anomaly_id: a.anomaly_id, trigger: 'manual' });
    const sm = (await api.diagnoses.list())[0];
    expect(sm.decomposition_target).toBe(ok.decomposition_target);
    for (const h of ok.hypotheses) expect(h.text_ru).toMatch(hypothesisPattern(h.code));
    expect(contractViolations).toEqual([]);
  });

  it('details.field — путь через точку, не JSON Pointer', async () => {
    const err = (await api.profile.putAnswers({ answers: { q03_channels: ['телепатия'] } } as never).catch((e: unknown) => e)) as ApiRequestError;
    expect(err).toMatchObject({ status: 422, code: 'validation_error' });
    expect(err.field).toBe('answers.q03_channels');
    expect(err.field).not.toMatch(/\//);
    const file = new File(['Дата;Сумма\n01.10.2026;100\n'], 'деньги.csv', { type: 'text/csv' });
    const e2 = (await api.uploads.create(file, { kind: 'money', mapping: { date: 'Дата', amount: 'Сумма' } } as ColumnMapping).catch((e: unknown) => e)) as ApiRequestError;
    expect(e2.code).toBe('mapping_invalid');
    expect(e2.field).toMatch(/^mapping(\.|$)/);
    expect(e2.field).not.toMatch(/\//);
  });
});

describe('новый пользователь: настройка, анкета R13, загрузки R21, удаление', () => {
  it('проходит все пути и не нарушает схемы', async () => {
    resetDb();
    await expect(api.auth.me()).rejects.toMatchObject({ status: 401, code: 'unauthorized' });
    await api.auth.register('new@pulse.test', 'test-pass-123');
    await expect(api.auth.register('new@pulse.test', 'test-pass-123')).rejects.toMatchObject({ code: 'email_taken' });
    await expect(api.company.create({ name: 'x'.repeat(81), industry: 'Торговля', currency: 'KZT' })).rejects.toMatchObject({ code: 'validation_error', field: 'name' });
    await api.company.create({ name: 'Фирма', industry: 'Торговля', currency: 'KZT' });
    await expect(api.profile.get()).rejects.toMatchObject({ code: 'not_found' });

    // R13: незавершённая версия правится на месте.
    let p = await api.profile.putAnswers({ answers: { q01_customer_type: 'b2c' } });
    expect(p.version).toBe(1);
    p = await api.profile.putAnswers({ answers: { ...p.answers, q02_value_drivers: ['price'] } });
    expect(p.version).toBe(1);
    await expect(api.profile.generateCard()).rejects.toMatchObject({ code: 'profile_incomplete' });
    p = await api.profile.putAnswers({
      answers: { q01_customer_type: 'b2c', q02_value_drivers: ['price'], q03_channels: ['offline'], q04_relationship: 'repeat', q05_revenue_model: ['sale'], q06_key_resources: null, q07_core_activity: 'trade', q08_supplier_dependency: 'one', q09_top_costs: ['rent'] },
    });
    expect(p).toMatchObject({ version: 1, is_complete: true });
    const card = await api.profile.generateCard();
    expect(card.card_text.length).toBeLessThanOrEqual(800);
    p = await api.profile.putCard({ card_text: card.card_text, card_source: card.card_source });
    expect(p.version).toBe(2); // завершённая версия неизменяема

    const pre = await api.wheel.latest();
    expect(pre.kind).toBe('preliminary');
    expect(pre.axes.find((a) => a.block === 'key_activities')!.source).toBe('none');

    // Продажи: «Цена» вместо «Суммы», без количества (R21).
    const sales = csv('продажи.csv', 'Дата;Товар;Цена;Клиент\n05.10.2026;Кофе;1500;А\n06.10.2026;Чай;700;\n07.10.2026;Кофе;1500;Б\n07.10.2026;Кофе;1500;Б\nабв;Кофе;1;А\n');
    const preview = await api.uploads.preview(sales, { kind: 'sales' });
    expect(preview.suggested_mapping?.mapping).toMatchObject({ date: 'Дата', product: 'Товар', unit_price: 'Цена' });
    const created = await api.uploads.create(sales, { kind: 'sales', mapping: { date: 'Дата', product: 'Товар', unit_price: 'Цена', customer: 'Клиент' } });
    expect(created.status).toBe('processing');
    const done = await poll(created.upload_id!);
    expect(done.status).toBe('done');
    // R9: загружено + отброшено = всего; точные дубли загружены и посчитаны.
    expect(done.rows_loaded + done.rows_dropped).toBe(done.rows_total);
    expect(done.exact_duplicate_rows).toBe(1);
    const codes = done.issues.map((i) => i.code);
    expect(codes).toEqual(expect.arrayContaining(['quantity_defaulted', 'amount_computed', 'bad_date', 'exact_duplicates', 'empty_optional']));
    expect(done.issues.find((i) => i.code === 'quantity_defaulted')!.column).toBeNull();

    // Деньги тремя способами направления.
    const ways: [string, string, ColumnMapping][] = [
      ['деньги1.csv', 'Дата;Сумма;Тип;Статья\n01.10.2026;1000;Приход;Выручка\n02.10.2026;300;Расход;Аренда\n03.10.2026;50;Перевод;Связь\n', { kind: 'money', mapping: { date: 'Дата', amount: 'Сумма', direction: 'Тип', category: 'Статья' }, direction_values: { in: ['Приход'], out: ['Расход'] } }],
      ['деньги2.csv', 'Дата;Приход;Расход;Контрагент\n01.11.2026;1000;;Банк\n02.11.2026;;300;Аренда\n03.11.2026;10;20;Связь\n', { kind: 'money', mapping: { date: 'Дата', amount_in: 'Приход', amount_out: 'Расход', counterparty: 'Контрагент' } }],
      ['деньги3.csv', 'Дата;Сумма;Назначение\n01.09.2026;1000;Выручка\n02.09.2026;-300;Аренда\n03.09.2026;0;Связь\n', { kind: 'money', mapping: { date: 'Дата', amount: 'Сумма', category: 'Назначение' }, direction_from_sign: true }],
    ];
    for (const [name, text, mapping] of ways) {
      const r = await poll((await api.uploads.create(csv(name, text), mapping)).upload_id!);
      expect(r.status, name).toBe('done');
      expect(r.rows_loaded + r.rows_dropped).toBe(r.rows_total);
      // v1.2.4: сумма 0 при направлении по знаку — amount_not_positive (error, строка отброшена).
      if (name === 'деньги3.csv') expect(r.issues.find((i) => i.code === 'amount_not_positive')).toMatchObject({ severity: 'error', count: 1 });
    }
    // Два способа сразу — не проходит схему ColumnMapping (oneOf).
    await expect(
      api.uploads.create(csv('x.csv', 'Дата;Сумма;Тип;Приход;Расход\n'), { kind: 'money', mapping: { date: 'Дата', amount: 'Сумма', direction: 'Тип', amount_in: 'Приход', amount_out: 'Расход' } } as ColumnMapping),
    ).rejects.toMatchObject({ code: 'mapping_invalid' });
    // Столбца нет в файле — needs_mapping (200, без записи).
    const nm = await api.uploads.create(csv('y.csv', 'Дата;Товар;Сумма\n01.10.2026;Кофе;100\n'), { kind: 'sales', mapping: { date: 'Дата', product: 'Товар', amount: 'Итого' } });
    expect(nm).toMatchObject({ status: 'needs_mapping', upload_id: null, rows_loaded: 0 });
    // Повторная загрузка того же файла: строки уже в базе (duplicate_existing, info).
    const again = await poll((await api.uploads.create(sales, { kind: 'sales', mapping: { date: 'Дата', product: 'Товар', unit_price: 'Цена', customer: 'Клиент' } })).upload_id!);
    expect(again.issues.find((i) => i.code === 'duplicate_existing')?.severity).toBe('info');

    const cov = await api.data.coverage();
    expect(cov.sales && cov.money).toBeTruthy();
    const cm = await api.categoryMap.get();
    await api.categoryMap.put([{ direction: 'out', category: cm.find((c) => c.direction === 'out')!.category, cost_class: 'opex' }]);
    await api.indicators.list();
    await api.anomalies.list();
    await expect(api.forecast.get('revenue')).rejects.toMatchObject({ code: 'not_enough_data' });
    await expect(api.diagnoses.create({ problem_type: 'cash_gap', period: '2026-10' })).rejects.toMatchObject({ code: 'not_enough_data' });
    await expect(api.company.update({ currency: 'USD' })).rejects.toMatchObject({ code: 'currency_locked' });
    await api.company.update({ name: 'Фирма 2', opening_balance: 100000, opening_balance_date: '2026-09-01' });

    const all = await api.uploads.list();
    await api.uploads.delete(all[0].upload_id!);
    await api.auth.logout();
    await api.auth.login('new@pulse.test', 'test-pass-123');
    await api.account.delete();
    await expect(api.auth.me()).rejects.toMatchObject({ status: 401 });
    expect(contractViolations).toEqual([]);
  });

  it('каждый путь раздела 11 вызван хотя бы раз', () => {
    const missing = ROUTES.map((r) => r.id).filter((id) => !hits.has(id));
    expect(missing).toEqual([]);
  });
});
