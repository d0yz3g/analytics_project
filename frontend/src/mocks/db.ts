/**
 * Состояние моков (localStorage) и «вид» данных компании для обработчиков API.
 *
 * Демо-компания = набор mock_data_v1.2.3 (настоящие выходы модулей, src/mocks/datasets) + то, что пользователь
 * сделал в интерфейсе: правки профиля, удалённые и новые загрузки, диагностики, просмотренные отклонения.
 * Показатели, отклонения, прогнозы и снимки колеса набора отдаются как есть. «Модули» src/mocks/engine считают
 * только месяцы, которых в наборе нет (загруженные пользователем сверх данных), и данные новых пользователей.
 */
import type {
  Anomaly,
  BusinessProfile,
  CategoryMapEntry,
  Company,
  CostClass,
  DataCoverage,
  Diagnosis,
  Forecast,
  Indicator,
  IndicatorKey,
  UploadReport,
  WheelSnapshot,
} from '../contracts/generated';
import { DATASETS, datasetSync, isDatasetId, loadDataset, type Dataset, type DatasetId } from './datasets';
import { computeSeries, isComplete, seriesOf, toIndicators, type Series } from './engine/indicators';
import { detectAnomalies, forecastFor } from './engine/monitoring';
import { fullSnapshot, preliminarySnapshot } from './engine/wheel';
import { mergeParts, type CompanyData, type DataPart } from './model';
import { monthsBetween, uuidFrom } from './util';

export const DEMO_EMAIL = 'demo@pulse.test';
export const DEMO_PASSWORD = 'demo-pulse-2026';

export interface StoredUpload {
  report: UploadReport;
  /** Агрегаты строк загрузки пользователя; у загрузок набора — null (их данные — в наборе). */
  part: DataPart | null;
  keys: string[];
  /** Загрузка из набора mock_data. */
  base?: boolean;
  /** Мс: когда закончится обработка (status = processing до этого времени). */
  readyAt?: number;
  final?: UploadReport;
}

export interface CompanyState {
  company: Company;
  dataset: DatasetId | null;
  /** Набор ещё не развёрнут в состояние (профиль, загрузки, диагностики набора). */
  pending?: boolean;
  profiles: BusinessProfile[];
  uploads: StoredUpload[];
  diagnoses: Diagnosis[];
  seen: Record<string, string>;
  categoryMap: CategoryMapEntry[];
}

export interface UserRec {
  user_id: string;
  email: string;
  password: string;
  created_at: string;
}

export interface Db {
  users: UserRec[];
  sessionUserId: string | null;
  companies: Record<string, CompanyState>;
}

const STORAGE_KEY = 'pulse.mock.db.v4';
const DATASET_KEY = 'pulse.mock.dataset';

export function getDatasetId(): DatasetId {
  try {
    const v = localStorage.getItem(DATASET_KEY);
    if (isDatasetId(v)) return v;
  } catch {
    /* хранилище недоступно */
  }
  return 'coffee';
}

export function setDatasetId(id: DatasetId): void {
  try {
    localStorage.setItem(DATASET_KEY, id);
  } catch {
    /* хранилище недоступно */
  }
}

// ---------- Засев ----------

export function seedDb(): Db {
  const id = getDatasetId();
  const demo: UserRec = { user_id: uuidFrom('user:demo'), email: DEMO_EMAIL, password: DEMO_PASSWORD, created_at: '2026-11-19T08:00:00Z' };
  const placeholder = { company_id: '', name: '', industry: '', currency: 'KZT', timezone: 'Asia/Almaty' } as Company;
  return {
    users: [demo],
    sessionUserId: null,
    companies: { [demo.user_id]: { company: placeholder, dataset: id, pending: true, profiles: [], uploads: [], diagnoses: [], seen: {}, categoryMap: [] } },
  };
}

/** Развернуть набор в состояние компании (один раз, после ленивой загрузки файлов набора). */
export async function hydrate(st: CompanyState): Promise<boolean> {
  if (!st.dataset) return false;
  const d = await loadDataset(st.dataset);
  if (!st.pending) return false;
  st.company = { ...d.company };
  st.profiles = [d.profile];
  st.uploads = d.uploads.map((r) => ({ report: r, part: null, keys: [], base: true }));
  st.diagnoses = [...d.diagnoses];
  delete st.pending;
  return true;
}

export { DATASETS };

let memory: Db | null = null;

export function loadDb(): Db {
  if (memory) return memory;
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    memory = raw ? (JSON.parse(raw) as Db) : seedDb();
  } catch {
    memory = seedDb();
  }
  return memory;
}

export function saveDb(db: Db): void {
  memory = db;
  generation++;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(db));
  } catch {
    /* хранилище недоступно или переполнено: работаем в памяти */
  }
}

export function resetDb(opts: { loginDemo?: boolean } = {}): void {
  memory = seedDb();
  if (opts.loginDemo) memory.sessionUserId = memory.users[0].user_id;
  saveDb(memory);
}

// ---------- Данные пользователя (engine) ----------

let generation = 0;
const DEFAULT_CLASS = { in: 'revenue', out: 'opex' } as const;

export function categoryEntries(st: CompanyState): CategoryMapEntry[] {
  const map = new Map<string, CategoryMapEntry>();
  for (const c of st.categoryMap) map.set(`${c.direction}|${c.category}`, { ...c, is_default: false });
  for (const m of Object.values(userPart(st).money))
    for (const l of m.lines) {
      const k = `${l.direction}|${l.category}`;
      if (!map.has(k)) map.set(k, { direction: l.direction, category: l.category, cost_class: DEFAULT_CLASS[l.direction], is_default: true });
    }
  return [...map.values()].sort((a, b) => a.direction.localeCompare(b.direction) || a.category.localeCompare(b.category, 'ru'));
}

function userPart(st: CompanyState): DataPart {
  return mergeParts(st.uploads.filter((u) => u.part && u.report.status === 'done').map((u) => u.part!));
}

function userData(st: CompanyState): CompanyData {
  const raw = userPart(st);
  const classes = new Map(st.categoryMap.map((e) => [`${e.direction}|${e.category}`, e.cost_class]));
  const salesRows = Object.values(raw.sales).reduce((a, m) => a + m.rows, 0);
  const costRows = Object.values(raw.sales).filter((m) => m.cost !== null).reduce((a, m) => a + m.rows, 0);
  return {
    ...raw,
    classOf: (dir, cat) => (classes.get(`${dir}|${cat}`) ?? DEFAULT_CLASS[dir]) as CostClass,
    cogsFromUnitCost: salesRows > 0 && costRows / salesRows >= 0.95,
    openingBalance: st.company.opening_balance !== undefined && st.company.opening_balance_date ? { amount: st.company.opening_balance, date: st.company.opening_balance_date } : null,
  };
}

// ---------- Вид данных компании ----------

export interface View {
  /** Набор mock_data (null — новый пользователь). */
  dataset: Dataset | null;
  /** Месяцы набора, ещё покрытые его загрузками (удалённая загрузка убирает свои месяцы). */
  basePeriods: Set<string>;
  /** Месяцы, посчитанные engine (нет в наборе). */
  extraPeriods: Set<string>;
  indicators: Indicator[];
  series: Series;
  complete: (p: string) => boolean;
  anomalies: Anomaly[];
  /** Данные пользователя (для диагностики по строкам у новых пользователей). */
  data: CompanyData;
  dataSeries: Series;
}

const cache = new Map<string, { gen: number; value: View }>();

export function view(st: CompanyState): View {
  const key = st.company.company_id;
  const hit = cache.get(key);
  if (hit && hit.gen === generation) return hit.value;
  const ds = st.dataset ? datasetSync(st.dataset) : null;
  const data = userData(st);
  const dataSeries = computeSeries(data);
  const basePeriods = new Set<string>();
  if (ds)
    for (const u of st.uploads)
      if (u.base && u.report.period_from && u.report.period_to) for (const p of monthsBetween(u.report.period_from, u.report.period_to)) basePeriods.add(p);
  const baseIndicators = ds ? ds.indicators.filter((i) => basePeriods.has(i.period)) : [];

  // Месяцы engine — только те, которых нет в наборе.
  const extraPeriods = new Set<string>();
  for (const m of dataSeries.values()) for (const p of m.keys()) if (!basePeriods.has(p)) extraPeriods.add(p);
  const series = seriesOf(baseIndicators);
  for (const [k, m] of dataSeries)
    for (const [p, v] of m)
      if (extraPeriods.has(p)) {
        if (!series.has(k)) series.set(k, new Map());
        series.get(k)!.set(p, v);
      }
  const baseComplete = new Map(baseIndicators.map((i) => [i.period, i.period_complete]));
  const complete = (p: string) => baseComplete.get(p) ?? isComplete(data, p);
  const indicators = [...baseIndicators, ...toIndicators(series, complete, extraPeriods)];

  // Отклонения: набора (с anomaly_id, который в БД присваивает API) + engine для дополнительных месяцев.
  const withId = (a: Anomaly): Anomaly => ({ ...a, anomaly_id: a.anomaly_id ?? uuidFrom(`anomaly:${key}:${a.indicator_key}:${a.period}`) });
  const anomalies = [
    ...(ds ? ds.anomalies.filter((a) => basePeriods.has(a.period)).map(withId) : []),
    ...detectAnomalies(series, complete, key, ds ? extraPeriods : undefined),
  ]
    .map((a) => ({ ...a, seen_at: st.seen[a.anomaly_id!] ?? a.seen_at ?? null }))
    .sort((a, b) => b.period.localeCompare(a.period));

  const value: View = { dataset: ds, basePeriods, extraPeriods, indicators, series, complete, anomalies, data, dataSeries };
  cache.set(key, { gen: generation, value });
  return value;
}

/** Прогноз: из набора, если он есть и новых месяцев нет; иначе — engine по рядам. */
export function forecastOf(st: CompanyState, key: IndicatorKey): Forecast | null {
  const v = view(st);
  const fromData = v.dataset?.forecasts.find((f) => f.key === key);
  if (fromData && v.extraPeriods.size === 0 && v.basePeriods.has(fromData.base_period)) return fromData;
  return forecastFor(v.series, v.complete, key);
}

/** Снимки колеса: полные от новых к старым, предварительный последним (паспорт v1.2.5, раздел 11). */
export function snapshotsOf(st: CompanyState): WheelSnapshot[] {
  const p = st.profiles[st.profiles.length - 1];
  if (!p || !p.is_complete) return [];
  const v = view(st);
  const full: WheelSnapshot[] = v.dataset ? v.dataset.snapshots.filter((s) => s.period && v.basePeriods.has(s.period)) : [];
  const engineFull = [...new Set([...v.extraPeriods])].filter((x) => v.complete(x)).sort().slice(-6);
  for (const period of v.dataset ? engineFull : [...new Set(v.indicators.map((i) => i.period))].filter((x) => v.complete(x)).sort().slice(-6))
    full.push(fullSnapshot(st.company.company_id, v.series, period, p.answers, p.version));
  const first = st.profiles.find((x) => x.is_complete) ?? p;
  const pre = v.dataset ? v.dataset.preliminary : preliminarySnapshot(st.company.company_id, first.answers, first.version, first.updated_at);
  return [...full.sort((a, b) => b.period!.localeCompare(a.period!)), pre];
}

/** Покрытие данных — по загрузкам (набора и пользователя). */
export function coverageOf(st: CompanyState): DataCoverage {
  const done = st.uploads.map((u) => u.report).filter((r) => r.status === 'done' && r.period_from && r.period_to);
  const span = (kind: 'sales' | 'money') => {
    const rs = done.filter((r) => r.kind === kind);
    if (!rs.length) return null;
    return {
      rows: rs.reduce((a, r) => a + r.rows_loaded, 0),
      period_from: rs.map((r) => r.period_from!).sort()[0],
      period_to: rs.map((r) => r.period_to!).sort().at(-1)!,
    };
  };
  const sales = span('sales');
  const money = span('money');
  const all = [sales, money].filter((x): x is NonNullable<typeof x> => !!x);
  const from = all.map((x) => x.period_from).sort()[0];
  const to = all.map((x) => x.period_to).sort().at(-1);
  const history = from && to ? monthsBetween(from, to).length : 0;
  return { sales, money, history_months: history, seasonality_available: history >= 12, has_opening_balance: st.company.opening_balance !== undefined };
}
