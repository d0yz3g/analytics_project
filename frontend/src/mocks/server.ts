/**
 * Мок-сервер: обработчики всех путей раздела 11 паспорта (таблица src/api/routes.ts).
 * Отвечает так же, как бэкенд: коды статусов, тела по схемам /contracts, ошибки в формате ApiError.
 * В разработке и в тестах каждый ответ сверяется со схемой (Ajv); нарушения копятся в contractViolations.
 */
import type {
  BusinessProfile,
  CategoryMapEntry,
  ColumnMapping,
  Company,
  CompanyCreate,
  CompanyUpdate,
  Diagnosis,
  DiagnosisRequest,
  DiagnosisSummary,
  IndicatorKey,
  ProfileAnswersUpdate,
  ProfileCardUpdate,
  UploadReport,
  User,
  WheelSnapshotSummary,
} from '../contracts/generated';
import registry from '@contracts/registries/indicator_registry.json';
import { CARD_MAX_LENGTH, QUESTIONS, isProfileComplete, validateAnswer, type ProfileAnswers } from '../contracts/questionnaire';
import { ERROR_SCHEMA, matchRoute } from '../api/routes';
import type { ApiRequest, ApiResponse, Transport } from '../api/transport';
import { exampleTriz, loadDataset } from './datasets';
import { categoryEntries, coverageOf, forecastOf, hydrate, loadDb, saveDb, snapshotsOf, view, type CompanyState, type Db, type StoredUpload } from './db';
import { buildDiagnosis, buildDiagnosisFromSeries, DiagnosisError } from './engine/diagnosis';
import { buildReport } from './engine/report';
import { trizFor } from './engine/wheel';
import { applyMapping, buildPreview, checkMapping, ImportError, readFile } from './importer';
import { getScenario } from './scenario';
import { randomUuid, uuidFrom } from './util';
import { validate } from '../contracts/validate';

type ErrCode = 'validation_error' | 'unauthorized' | 'not_found' | 'conflict' | 'email_taken' | 'company_exists' | 'profile_incomplete' | 'not_enough_data' | 'file_too_large' | 'unsupported_file_type' | 'file_unreadable' | 'mapping_invalid' | 'currency_locked' | 'internal_error';

class HttpError extends Error {
  constructor(
    readonly status: number,
    readonly code: ErrCode,
    message: string,
    readonly details?: Record<string, unknown>,
  ) {
    super(message);
  }
}

const fail = (status: number, code: ErrCode, message: string, details?: Record<string, unknown>): never => {
  throw new HttpError(status, code, message, details);
};

const now = () => new Date().toISOString();
const isTest = import.meta.env.MODE === 'test';
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

// ---------- Сессия и компания ----------

function userOf(db: Db): User & { password: string } {
  const u = db.users.find((x) => x.user_id === db.sessionUserId);
  if (!u) fail(401, 'unauthorized', 'Сессия истекла. Войдите снова.');
  return { user_id: u!.user_id, email: u!.email, created_at: u!.created_at, has_company: !!db.companies[u!.user_id], password: u!.password };
}

function publicUser(u: User & { password?: string }): User {
  return { user_id: u.user_id, email: u.email, created_at: u.created_at, has_company: u.has_company };
}

function stateOf(db: Db): CompanyState {
  const u = userOf(db);
  const st = db.companies[u.user_id];
  if (!st) fail(404, 'not_found', 'Компания ещё не создана.');
  return st!;
}

function latestProfile(st: CompanyState): BusinessProfile | null {
  return st.profiles[st.profiles.length - 1] ?? null;
}

function requireBody<T>(req: ApiRequest): T {
  if (req.json === undefined || req.json === null || typeof req.json !== 'object') fail(422, 'validation_error', 'Пустое тело запроса.');
  return req.json as T;
}

// ---------- Загрузки ----------

/** Готова ли обработка (status processing → done/failed). В тестах — сразу при первом опросе. */
function settle(u: StoredUpload): UploadReport {
  if (u.report.status === 'processing' && u.final && (isTest || Date.now() >= (u.readyAt ?? 0))) u.report = u.final;
  return u.report;
}

function existingKeys(st: CompanyState): Set<string> {
  return new Set(st.uploads.flatMap((u) => (u.report.status === 'done' ? u.keys : [])));
}

function classLookup(st: CompanyState) {
  const entries = categoryEntries(st);
  return (dir: 'in' | 'out', category: string) => {
    const e = entries.find((x) => x.direction === dir && x.category === category);
    return { cls: e?.cost_class ?? (dir === 'in' ? 'revenue' : 'opex'), mapped: !!e && !e.is_default };
  };
}

function mappingFromForm(form: FormData): ColumnMapping {
  const raw = form.get('column_mapping');
  let m: unknown;
  try {
    m = JSON.parse(String(raw ?? ''));
  } catch {
    fail(422, 'mapping_invalid', 'Сопоставление столбцов не прочитано.');
  }
  const errors = validate('column_mapping.schema.json', m);
  if (errors.length) fail(422, 'mapping_invalid', 'Сопоставление не соответствует контракту ColumnMapping: проверьте способ направления и обязательные поля.', { errors: errors.slice(0, 5), ...fieldOf(errors) });
  return m as ColumnMapping;
}

// ---------- Диагностика ----------

const SUMMARY = (d: Diagnosis): DiagnosisSummary => ({
  diagnosis_id: d.diagnosis_id,
  problem_type: d.problem_type,
  period: d.period,
  baseline_kind: d.baseline_kind,
  trigger: d.trigger,
  headline: d.headline,
  // v1.2.5: та же сумма, что в Diagnosis; для cash_gap список показывает её вместо headline.
  decomposition_target: d.decomposition_target,
  created_at: d.created_at,
  status: d.assessment?.status ?? null,
});

/** Доступность диагностики по DataCoverage (решение координатора). */
function missingFor(type: DiagnosisRequest['problem_type'], cov: ReturnType<typeof coverageOf>): string | null {
  if ((type === 'sales_drop' || type === 'profit_drop') && !cov.sales) return 'Нужны продажи.';
  if (type !== 'sales_drop' && !cov.money) return 'Нужно движение денег.';
  if (type === 'cash_gap' && !cov.has_opening_balance) return 'Нужен начальный остаток денег (настройки компании).';
  return null;
}

// ---------- Обработчики ----------

type Handler = (db: Db, req: ApiRequest, params: Record<string, string>) => Promise<ApiResponse> | ApiResponse;
const ok = (body: unknown, status = 200): ApiResponse => ({ status, body });
const noContent = (): ApiResponse => ({ status: 204, body: undefined });

const handlers: Record<string, Handler> = {
  'auth.register': (db, req) => {
    const b = requireBody<{ email?: string; password?: string }>(req);
    const email = String(b.email ?? '').trim().toLowerCase();
    if (!EMAIL_RE.test(email)) fail(422, 'validation_error', 'Проверьте адрес почты.', { field: 'email' });
    if (String(b.password ?? '').length < 8) fail(422, 'validation_error', 'Пароль должен быть не короче 8 знаков.', { field: 'password' });
    if (db.users.some((u) => u.email === email)) fail(409, 'email_taken', 'Эта почта уже зарегистрирована. Войдите.', { field: 'email' });
    const u = { user_id: randomUuid(), email, password: String(b.password), created_at: now() };
    db.users.push(u);
    db.sessionUserId = u.user_id;
    saveDb(db);
    return ok(publicUser({ ...u, has_company: false }), 201);
  },
  'auth.login': (db, req) => {
    const b = requireBody<{ email?: string; password?: string }>(req);
    const email = String(b.email ?? '').trim().toLowerCase();
    const u = db.users.find((x) => x.email === email);
    if (!u || u.password !== b.password) fail(401, 'unauthorized', 'Неверная почта или пароль.');
    db.sessionUserId = u!.user_id;
    saveDb(db);
    return ok(publicUser({ ...u!, has_company: !!db.companies[u!.user_id] }));
  },
  'auth.logout': (db) => {
    db.sessionUserId = null;
    saveDb(db);
    return noContent();
  },
  'auth.me': (db) => ok(publicUser(userOf(db))),
  'account.delete': (db) => {
    const u = userOf(db);
    db.users = db.users.filter((x) => x.user_id !== u.user_id);
    delete db.companies[u.user_id];
    db.sessionUserId = null;
    saveDb(db);
    return noContent();
  },

  'company.create': (db, req) => {
    const u = userOf(db);
    if (db.companies[u.user_id]) fail(409, 'company_exists', 'Компания уже создана: в MVP одна компания на пользователя.');
    const b = requireBody<CompanyCreate>(req);
    const company: Company = {
      company_id: randomUuid(),
      name: b.name.trim(),
      industry: b.industry.trim(),
      currency: b.currency,
      timezone: b.timezone ?? 'Asia/Almaty',
      ...(b.opening_balance !== undefined ? { opening_balance: b.opening_balance, opening_balance_date: b.opening_balance_date } : {}),
    };
    db.companies[u.user_id] = { company, dataset: null, profiles: [], uploads: [], diagnoses: [], seen: {}, categoryMap: [] };
    saveDb(db);
    return ok(company, 201);
  },
  'company.get': (db) => ok(stateOf(db).company),
  'company.update': (db, req) => {
    const st = stateOf(db);
    const b = requireBody<CompanyUpdate>(req);
    const c = { ...st.company };
    if (b.currency && b.currency !== c.currency) {
      const cov = coverageOf(st);
      if (cov.sales || cov.money) fail(409, 'currency_locked', 'Валюту нельзя изменить после загрузки данных: суммы уже записаны в прежней валюте.', { field: 'currency' });
      c.currency = b.currency;
    }
    if (b.name !== undefined) c.name = b.name.trim();
    if (b.industry !== undefined) c.industry = b.industry.trim();
    if (b.timezone !== undefined) c.timezone = b.timezone;
    if ('opening_balance' in b || 'opening_balance_date' in b) {
      const amount = b.opening_balance ?? null;
      const date = b.opening_balance_date ?? null;
      if ((amount === null) !== (date === null)) fail(422, 'validation_error', 'Начальный остаток и дату нужно указать вместе или очистить оба поля.', { field: 'opening_balance' });
      delete c.opening_balance;
      delete c.opening_balance_date;
      if (amount !== null) Object.assign(c, { opening_balance: amount, opening_balance_date: date });
    }
    st.company = c;
    // Название, отрасль и валюта копируются в профиль (BusinessProfile).
    st.profiles = st.profiles.map((p) => ({ ...p, name: c.name, industry: c.industry, currency: c.currency }));
    saveDb(db);
    return ok(c);
  },

  'profile.get': (db) => {
    const p = latestProfile(stateOf(db));
    if (!p) fail(404, 'not_found', 'Профиль ещё не начат.');
    return ok(p);
  },
  'profile.answers': (db, req) => {
    const st = stateOf(db);
    const b = requireBody<ProfileAnswersUpdate>(req);
    const answers = b.answers as ProfileAnswers;
    for (const q of QUESTIONS) {
      if (!(q.key in answers)) continue;
      const e = validateAnswer(q, answers[q.key]);
      if (e) fail(422, 'validation_error', `${q.blockName}: ${e}`, { field: q.key });
    }
    const cur = latestProfile(st);
    const base: BusinessProfile = {
      company_id: st.company.company_id,
      name: st.company.name,
      industry: st.company.industry,
      currency: st.company.currency,
      answers,
      card_text: cur?.card_text ?? '',
      card_source: cur?.card_source ?? 'template',
      version: 1,
      updated_at: now(),
      is_complete: isProfileComplete(answers),
    };
    // R13: незавершённая версия правится на месте, завершённая даёт новую версию.
    if (cur && !cur.is_complete) st.profiles[st.profiles.length - 1] = { ...base, version: cur.version };
    else st.profiles.push({ ...base, version: (cur?.version ?? 0) + 1 });
    saveDb(db);
    return ok(latestProfile(st));
  },
  'profile.card.generate': (db) => {
    const st = stateOf(db);
    const p = latestProfile(st);
    if (!p || !p.is_complete) fail(409, 'profile_incomplete', 'Сначала ответьте на все 9 вопросов анкеты.');
    return ok({ card_text: templateCard(p!.answers), card_source: getScenario() === 'llm_down' ? 'template' : 'llm' });
  },
  'profile.card': (db, req) => {
    const st = stateOf(db);
    const b = requireBody<ProfileCardUpdate>(req);
    const cur = latestProfile(st);
    if (!cur) fail(409, 'profile_incomplete', 'Сначала заполните анкету.');
    if (b.card_text.length > CARD_MAX_LENGTH) fail(422, 'validation_error', `Карточка не длиннее ${CARD_MAX_LENGTH} знаков.`, { field: 'card_text' });
    const next = { ...cur!, card_text: b.card_text, card_source: b.card_source, updated_at: now() };
    // R13: новая версия, если текущая завершена; иначе правка на месте.
    if (cur!.is_complete) st.profiles.push({ ...next, version: cur!.version + 1 });
    else st.profiles[st.profiles.length - 1] = next;
    saveDb(db);
    return ok(latestProfile(st));
  },
  'profile.versions': (db) =>
    ok([...stateOf(db).profiles].reverse().map((p) => ({ version: p.version, card_source: p.card_source, is_complete: p.is_complete, updated_at: p.updated_at }))),
  'profile.version': (db, _req, params) => {
    const p = stateOf(db).profiles.find((x) => x.version === Number(params.version));
    if (!p) fail(404, 'not_found', 'Такой версии профиля нет.');
    return ok(p);
  },

  'uploads.preview': async (db, req) => {
    stateOf(db);
    const form = req.form ?? fail(422, 'validation_error', 'Файл не передан.');
    const file = form.get('file');
    if (!(file instanceof File)) fail(422, 'validation_error', 'Файл не передан.', { field: 'file' });
    const kind = (form.get('kind') as 'sales' | 'money' | null) ?? undefined;
    try {
      const parsed = await readFile(file as File, kind, (form.get('sheet') as string) || undefined, Number(form.get('header_row')) || undefined);
      return ok(buildPreview(parsed, kind));
    } catch (e) {
      if (e instanceof ImportError) fail(e.code === 'file_too_large' ? 413 : 422, e.code, e.message, e.field ? { field: e.field } : undefined);
      throw e;
    }
  },
  'uploads.create': async (db, req) => {
    const st = stateOf(db);
    const form = req.form ?? fail(422, 'validation_error', 'Файл не передан.');
    const file = form.get('file');
    if (!(file instanceof File)) fail(422, 'validation_error', 'Файл не передан.', { field: 'file' });
    const mapping = mappingFromForm(form);
    let parsed;
    try {
      parsed = await readFile(file as File, mapping.kind, mapping.sheet, mapping.header_row);
    } catch (e) {
      if (e instanceof ImportError) fail(e.code === 'file_too_large' ? 413 : 422, e.code, e.message, e.field ? { field: e.field } : undefined);
      throw e;
    }
    const created = now();
    const problem = checkMapping(mapping, parsed.columns);
    if (problem) {
      // R9: needs_mapping только в ответе API, запись не создаётся.
      const suggested = buildPreview(parsed, mapping.kind).suggested_mapping;
      return ok({
        upload_id: null,
        kind: mapping.kind,
        filename: (file as File).name,
        status: 'needs_mapping',
        column_mapping: suggested,
        rows_total: parsed.rows.length,
        rows_loaded: 0,
        rows_dropped: 0,
        issues: [],
        period_from: null,
        period_to: null,
        error_message_ru: problem,
        created_at: created,
        finished_at: null,
      } satisfies UploadReport);
    }
    const res = applyMapping(parsed, mapping, { currency: st.company.currency, existingKeys: existingKeys(st), classOf: classLookup(st) });
    const upload_id = randomUuid();
    const base = { upload_id, filename: (file as File).name, column_mapping: mapping, created_at: created };
    const processing: UploadReport = {
      ...base,
      kind: mapping.kind,
      status: 'processing',
      rows_total: res.report.rows_total,
      rows_loaded: 0,
      rows_dropped: 0,
      issues: [],
      period_from: null,
      period_to: null,
      error_message_ru: null,
      finished_at: null,
    };
    const final: UploadReport = { ...base, ...res.report, finished_at: now() };
    st.uploads.unshift({ report: processing, final, part: res.part, keys: res.keys, readyAt: Date.now() + (getScenario() === 'slow' ? 6000 : 1600) });
    saveDb(db);
    return ok(processing, 202);
  },
  'uploads.list': (db) => {
    const st = stateOf(db);
    const list = st.uploads.map(settle);
    saveDb(db);
    return ok([...list].sort((a, b) => b.created_at.localeCompare(a.created_at)));
  },
  'uploads.get': (db, _req, params) => {
    const st = stateOf(db);
    const u = st.uploads.find((x) => x.report.upload_id === params.upload_id);
    if (!u) fail(404, 'not_found', 'Загрузка не найдена.');
    const r = settle(u!);
    saveDb(db);
    return ok(r);
  },
  'uploads.delete': (db, _req, params) => {
    const st = stateOf(db);
    const before = st.uploads.length;
    st.uploads = st.uploads.filter((x) => x.report.upload_id !== params.upload_id);
    if (st.uploads.length === before) fail(404, 'not_found', 'Загрузка не найдена.');
    saveDb(db);
    return noContent();
  },
  'data.coverage': (db) => ok(coverageOf(stateOf(db))),
  'categoryMap.get': (db) => ok(categoryEntries(stateOf(db))),
  'categoryMap.put': (db, req) => {
    const st = stateOf(db);
    const b = requireBody<{ entries: CategoryMapEntry[] }>(req);
    for (const e of b.entries) {
      const allowed = e.direction === 'in' ? ['revenue', 'other_income', 'financing'] : ['cogs', 'opex', 'tax', 'capex', 'financing'];
      if (!allowed.includes(e.cost_class)) fail(422, 'validation_error', `Класс «${e.cost_class}» недопустим для направления ${e.direction}.`);
      st.categoryMap = st.categoryMap.filter((x) => !(x.direction === e.direction && x.category === e.category));
      st.categoryMap.push({ direction: e.direction, category: e.category, cost_class: e.cost_class });
    }
    saveDb(db);
    return ok(categoryEntries(st));
  },

  'indicators.registry': () => ok(registry.items),
  'indicators.list': (db) => ok(view(stateOf(db)).indicators),
  'forecast.get': (db, req) => {
    const st = stateOf(db);
    const key = String(req.query?.key ?? 'revenue') as IndicatorKey;
    if (!registry.items.some((r) => r.key === key)) fail(422, 'validation_error', 'Неизвестный показатель.', { field: 'key' });
    const f = forecastOf(st, key);
    if (!f) fail(422, 'not_enough_data', 'Для прогноза нужно не меньше 6 полных месяцев этого показателя.');
    return ok(f);
  },
  'anomalies.list': (db) => ok(view(stateOf(db)).anomalies),
  'anomalies.seen': (db, _req, params) => {
    const st = stateOf(db);
    st.seen[params.anomaly_id] = now();
    saveDb(db);
    return noContent();
  },

  'diagnoses.create': (db, req) => {
    const st = stateOf(db);
    const b = requireBody<DiagnosisRequest>(req);
    const baseline_kind = b.baseline_kind ?? 'prev_period';
    const anomaly_id = b.anomaly_id ?? null;
    const v = view(st);
    if (anomaly_id) {
      // Раздел 11 v1.2.5: запуск из отклонения. Отклонение должно существовать; другой месяц → 422, details.field = "period".
      const a = v.anomalies.find((x) => x.anomaly_id === anomaly_id);
      if (!a) fail(422, 'validation_error', 'Отклонение, из которого запущена диагностика, не найдено. Откройте его заново из списка.', { field: 'anomaly_id' });
      if (a!.period !== b.period) fail(422, 'validation_error', 'Месяц диагностики не совпадает с месяцем отклонения.', { field: 'period' });
    }
    const cov = coverageOf(st);
    const miss = missingFor(b.problem_type, cov);
    if (miss) fail(422, 'not_enough_data', `Недостаточно данных для этой диагностики. ${miss}`);
    const profile = latestProfile(st);
    const profile_version = b.use_profile === false ? null : profile?.version ?? null;
    const ref = dataDiagnosisFor(st, { problem_type: b.problem_type, period: b.period, baseline_kind });
    let d: Diagnosis;
    if (ref) {
      // Выход Ч8 из набора для этого месяца и базы сравнения.
      d = { ...(JSON.parse(JSON.stringify(ref)) as Diagnosis), diagnosis_id: randomUuid(), trigger: 'manual', anomaly_id, profile_version, created_at: now() };
      if (profile_version === null && d.assessment) d.assessment.profile_dimensions = [];
    } else {
      const ids = { diagnosis_id: randomUuid(), profile_version, created_at: now(), rows_dropped: st.uploads.reduce((a, u) => a + (u.report.status === 'done' ? u.report.rows_dropped : 0), 0) };
      const r = { problem_type: b.problem_type, period: b.period, baseline_kind, anomaly_id };
      try {
        d = v.dataset
          ? buildDiagnosisFromSeries(v.series, r, { ...ids, rows_used: st.uploads.reduce((a, u) => a + (u.report.status === 'done' ? u.report.rows_loaded : 0), 0) })
          : buildDiagnosis(v.data, v.dataSeries, r, ids);
      } catch (e) {
        if (e instanceof DiagnosisError) fail(422, 'not_enough_data', `Недостаточно данных: ${e.message}.`);
        throw e;
      }
    }
    st.diagnoses.unshift(d!);
    saveDb(db);
    return ok(d!, 201);
  },
  'diagnoses.list': (db) => ok(stateOf(db).diagnoses.map(SUMMARY)),
  'diagnoses.get': (db, _req, params) => {
    const d = stateOf(db).diagnoses.find((x) => x.diagnosis_id === params.diagnosis_id);
    if (!d) fail(404, 'not_found', 'Диагностика не найдена. Запустите её заново.');
    return ok(d);
  },
  'diagnoses.report': (db, _req, params) => {
    const st = stateOf(db);
    const d = st.diagnoses.find((x) => x.diagnosis_id === params.diagnosis_id);
    if (!d) fail(404, 'not_found', 'Диагностика не найдена. Запустите её заново.');
    if (getScenario() === 'report_error') fail(500, 'internal_error', 'Отчёт не построен: числа текста не сошлись со сверкой. Повторите позже.');
    const ref = sourceOf(st, d!);
    const dataReport = ref && view(st).dataset?.reports.find((r) => r.diagnosis_id === ref.diagnosis_id);
    if (dataReport) return ok({ ...dataReport, diagnosis_id: d!.diagnosis_id, report_id: d!.diagnosis_id === ref!.diagnosis_id ? dataReport.report_id : uuidFrom(`report:${d!.diagnosis_id}`) });
    const p = latestProfile(st);
    return ok(buildReport(d!, st.company.currency, getScenario() === 'llm_down' ? 'template' : 'llm', d!.profile_version ? p?.card_text ?? null : null));
  },

  'wheel.list': (db) => {
    // Порядок задаёт snapshotsOf: полные от новых к старым, предварительный последним (раздел 11 v1.2.5).
    const list: WheelSnapshotSummary[] = snapshotsOf(stateOf(db)).map((s) => ({ snapshot_id: s.snapshot_id, kind: s.kind, period: s.period, created_at: s.created_at }));
    return ok(list);
  },
  'wheel.latest': (db) => {
    const snaps = snapshotsOf(stateOf(db));
    const s = snaps.find((x) => x.kind === 'full') ?? snaps[0];
    if (!s) fail(404, 'not_found', 'Колесо ещё не построено: заполните анкету.');
    return ok(s);
  },
  'wheel.get': (db, _req, params) => {
    const s = snapshotsOf(stateOf(db)).find((x) => x.snapshot_id === params.snapshot_id);
    if (!s) fail(404, 'not_found', 'Снимок не найден.');
    return ok(s);
  },
  'wheel.triz': (db, _req, params) => {
    const st = stateOf(db);
    const snaps = snapshotsOf(st);
    const s = snaps.find((x) => x.snapshot_id === params.snapshot_id);
    if (!s) fail(404, 'not_found', 'Снимок не найден.');
    if (!view(st).dataset) return ok(trizFor(s!, getScenario() === 'llm_down'));
    // Набор: ТРИЗ-гипотез в данных нет — пример из contracts/examples к последнему полному снимку; снимок без гипотез → 200 [] (раздел 11 v1.2.5).
    return ok(s === snaps.find((x) => x.kind === 'full') ? exampleTriz(s!) : []);
  },

  health: () => ok({ status: 'ok' }),
};

/** Диагностика набора (выход Ч8) для этой постановки, если её месяцы ещё покрыты загрузками набора. */
function dataDiagnosisFor(st: CompanyState, r: Pick<Diagnosis, 'problem_type' | 'period' | 'baseline_kind'>): Diagnosis | null {
  const v = view(st);
  if (!v.dataset) return null;
  const d = v.dataset.diagnoses.find((x) => x.problem_type === r.problem_type && x.period === r.period && x.baseline_kind === r.baseline_kind);
  if (!d || !v.basePeriods.has(d.period) || !v.basePeriods.has(d.baseline_period)) return null;
  return d;
}

/** Из какой диагностики набора получена эта (копия с новым id) — для выдачи отчёта Ч9 из набора. */
function sourceOf(st: CompanyState, d: Diagnosis): Diagnosis | null {
  const ref = dataDiagnosisFor(st, d);
  if (!ref) return null;
  const strip = (x: Diagnosis) => JSON.stringify({ ...x, diagnosis_id: '', created_at: '', trigger: '', profile_version: 0, anomaly_id: null, assessment: x.assessment ? { ...x.assessment, profile_dimensions: [] } : x.assessment });
  return strip(ref) === strip(d) ? ref : null;
}

/** Шаблонная карточка (TemplateProvider): только факты из ответов, без названия компании, ≤ 800 знаков. */
function templateCard(a: ProfileAnswers): string {
  const label = (key: keyof ProfileAnswers) => {
    const q = QUESTIONS.find((x) => x.key === key)!;
    const v = a[key];
    if (v === null || v === undefined) return null;
    return (Array.isArray(v) ? v : [v]).map((c) => q.options.find((o) => o.code === c)?.label.toLowerCase() ?? c).join(', ');
  };
  const parts = [
    label('q07_core_activity') && `Основная деятельность: ${label('q07_core_activity')}.`,
    label('q01_customer_type') && `Клиенты: ${label('q01_customer_type')}.`,
    label('q02_value_drivers') && `Выбирают за: ${label('q02_value_drivers')}.`,
    label('q03_channels') && `Каналы продаж: ${label('q03_channels')}.`,
    label('q04_relationship') && `Как покупают: ${label('q04_relationship')}.`,
    label('q05_revenue_model') && `Источники дохода: ${label('q05_revenue_model')}.`,
    label('q06_key_resources') && `Критично для работы: ${label('q06_key_resources')}.`,
    label('q08_supplier_dependency') && `Зависимость от поставщиков: ${label('q08_supplier_dependency')}.`,
    label('q09_top_costs') && `Крупнейшие расходы: ${label('q09_top_costs')}.`,
  ].filter(Boolean) as string[];
  const skipped = QUESTIONS.filter((q) => a[q.key] === null).map((q) => q.blockName.toLowerCase());
  if (skipped.length) parts.push(`Не указано: ${skipped.join(', ')}.`);
  const text = parts.join(' ');
  return text.length > CARD_MAX_LENGTH ? text.slice(0, CARD_MAX_LENGTH - 1) + '…' : text;
}

// ---------- Транспорт ----------

/** Нарушения контрактов, найденные валидатором в ответах моков (для тестов и консоли разработчика). */
export const contractViolations: string[] = [];

const SAFE_IN_ERROR_SCENARIO = new Set(['auth.me', 'auth.login', 'auth.logout', 'company.get', 'profile.get']);

export async function handle(req: ApiRequest): Promise<ApiResponse> {
  const match = matchRoute(req.method, req.path);
  if (!match) return { status: 404, body: { error: { code: 'not_found', message_ru: `Нет пути ${req.method} ${req.path}` } } };
  const db = loadDb();
  try {
    const st = db.sessionUserId ? db.companies[db.sessionUserId] : undefined;
    if (st?.dataset) {
      await loadDataset(st.dataset);
      if (await hydrate(st)) saveDb(db);
    }
    if (getScenario() === 'error' && !SAFE_IN_ERROR_SCENARIO.has(match.route.id)) fail(500, 'internal_error', 'Сервер временно недоступен. Повторите попытку.');
    if (typeof match.route.request === 'string' && match.route.request !== 'multipart') {
      const errs = validate(match.route.request, req.json ?? {});
      if (errs.length) fail(422, 'validation_error', 'Данные запроса не прошли проверку. Проверьте заполнение полей.', { errors: errs.slice(0, 5), ...fieldOf(errs) });
    }
    return await handlers[match.route.id](db, req, match.params);
  } catch (e) {
    if (e instanceof HttpError) return { status: e.status, body: { error: { code: e.code, message_ru: e.message, ...(e.details ? { details: e.details } : {}) } } };
    console.error(e);
    return { status: 500, body: { error: { code: 'internal_error', message_ru: 'Внутренняя ошибка мок-сервера.' } } };
  }
}

/** details.field (раздел 11 v1.2.5): путь поля через точку, не JSON Pointer — «/mapping/amount» → «mapping.amount», плюс недостающее свойство. */
export function fieldOf(errs: string[]): { field?: string } {
  const e = errs[0];
  if (!e) return {};
  // Индексы элементов массива отбрасываются: поле формы — сам список (answers.q03_channels, а не answers.q03_channels.0).
  const path = (e.match(/^(\/[^\s]*)/)?.[1] ?? '').split('/').filter((x) => x && !/^\d+$/.test(x));
  const missing = e.match(/"missingProperty":"([^"]+)"/)?.[1];
  if (missing) path.push(missing);
  return path.length ? { field: path.join('.') } : {};
}

/** Сверка ответа со схемой маршрута. */
export function checkResponse(req: ApiRequest, res: ApiResponse): string[] {
  const match = matchRoute(req.method, req.path);
  if (!match) return [];
  const where = `${req.method} ${req.path} → ${res.status}`;
  if (res.status >= 400) return validate(ERROR_SCHEMA, res.body).map((e) => `${where}: ${e}`);
  const spec = match.route.responses[res.status];
  if (!spec) return [`${where}: статус не описан в разделе 11`];
  if (spec.schema === null) return res.status === 204 && res.body !== undefined ? [`${where}: у 204 не должно быть тела`] : [];
  return validate(spec.schema, res.body, spec.array).map((e) => `${where}: ${e}`);
}

function delayFor(id: string): number {
  const base = id.startsWith('diagnoses.create') ? 1100 : id.startsWith('profile.card.generate') ? 900 : id.startsWith('uploads') ? 600 : 250;
  return getScenario() === 'slow' ? base * 6 : base;
}

export const mockTransport: Transport = async (req) => {
  const id = matchRoute(req.method, req.path)?.route.id ?? '';
  if (!isTest) await new Promise((r) => setTimeout(r, delayFor(id)));
  const res = await handle(req);
  // Ответ возвращается копией: страница не должна менять состояние моков.
  const body = res.body === undefined ? undefined : JSON.parse(JSON.stringify(res.body));
  if (import.meta.env.DEV || isTest) {
    const violations = checkResponse(req, { status: res.status, body });
    if (violations.length) {
      contractViolations.push(...violations);
      if (!isTest) console.error('[контракт] ответ мок-API не проходит схему', violations);
    }
  }
  return { status: res.status, body };
};

