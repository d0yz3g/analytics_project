/**
 * Клиент API: по функции на каждый путь раздела 11 паспорта. Типы — сгенерированные из схем.
 * Ответ не 2xx превращается в ApiRequestError с кодом из ApiError.
 */
import type {
  Anomaly,
  BusinessProfile,
  CardProposal,
  CategoryMapEntry,
  ColumnMapping,
  Company,
  CompanyCreate,
  CompanyUpdate,
  DataCoverage,
  Diagnosis,
  DiagnosisRequest,
  DiagnosisSummary,
  Forecast,
  Indicator,
  IndicatorKey,
  IndicatorRegistryItem,
  ProfileAnswersUpdate,
  ProfileCardUpdate,
  ProfileVersionSummary,
  Report,
  TrizHypothesis,
  UploadKind,
  UploadPreview,
  UploadReport,
  User,
  WheelSnapshot,
  WheelSnapshotSummary,
} from '../contracts/generated';
import { ApiRequestError, type ApiRequest, type Transport } from './transport';

export interface ApiClient {
  auth: {
    register(email: string, password: string): Promise<User>;
    login(email: string, password: string): Promise<User>;
    logout(): Promise<void>;
    me(): Promise<User>;
  };
  account: { delete(): Promise<void> };
  company: {
    create(body: CompanyCreate): Promise<Company>;
    get(): Promise<Company>;
    update(body: CompanyUpdate): Promise<Company>;
  };
  profile: {
    get(): Promise<BusinessProfile>;
    putAnswers(body: ProfileAnswersUpdate): Promise<BusinessProfile>;
    generateCard(): Promise<CardProposal>;
    putCard(body: ProfileCardUpdate): Promise<BusinessProfile>;
    versions(): Promise<ProfileVersionSummary[]>;
    version(v: number): Promise<BusinessProfile>;
  };
  uploads: {
    preview(file: File, opts?: { kind?: UploadKind; sheet?: string; header_row?: number }): Promise<UploadPreview>;
    /** 202 — processing, 200 — needs_mapping (запись не создана). */
    create(file: File, mapping: ColumnMapping): Promise<UploadReport>;
    list(): Promise<UploadReport[]>;
    get(id: string): Promise<UploadReport>;
    delete(id: string): Promise<void>;
  };
  data: { coverage(): Promise<DataCoverage> };
  categoryMap: {
    get(): Promise<CategoryMapEntry[]>;
    put(entries: CategoryMapEntry[]): Promise<CategoryMapEntry[]>;
  };
  indicators: {
    registry(): Promise<IndicatorRegistryItem[]>;
    list(): Promise<Indicator[]>;
  };
  forecast: { get(key: IndicatorKey): Promise<Forecast> };
  anomalies: {
    list(): Promise<Anomaly[]>;
    seen(id: string): Promise<void>;
  };
  diagnoses: {
    create(body: DiagnosisRequest): Promise<Diagnosis>;
    list(): Promise<DiagnosisSummary[]>;
    get(id: string): Promise<Diagnosis>;
    report(id: string): Promise<Report>;
  };
  wheel: {
    list(): Promise<WheelSnapshotSummary[]>;
    latest(): Promise<WheelSnapshot>;
    get(id: string): Promise<WheelSnapshot>;
    triz(id: string): Promise<TrizHypothesis[]>;
  };
  health(): Promise<{ status: string }>;
}

export function createClient(transport: Transport): ApiClient {
  async function call<T>(req: ApiRequest): Promise<T> {
    const res = await transport(req);
    if (res.status >= 200 && res.status < 300) return res.body as T;
    const err = (res.body as { error?: { code?: string; message_ru?: string; details?: Record<string, unknown> } } | undefined)?.error;
    throw new ApiRequestError(
      res.status,
      (err?.code as ApiRequestError['code']) ?? 'internal_error',
      err?.message_ru ?? 'Сервер вернул ошибку. Повторите попытку.',
      err?.details,
    );
  }
  const enc = encodeURIComponent;

  return {
    auth: {
      register: (email, password) => call({ method: 'POST', path: '/auth/register', json: { email, password } }),
      login: (email, password) => call({ method: 'POST', path: '/auth/login', json: { email, password } }),
      logout: () => call({ method: 'POST', path: '/auth/logout' }),
      me: () => call({ method: 'GET', path: '/auth/me' }),
    },
    account: { delete: () => call({ method: 'DELETE', path: '/account' }) },
    company: {
      create: (body) => call({ method: 'POST', path: '/company', json: body }),
      get: () => call({ method: 'GET', path: '/company' }),
      update: (body) => call({ method: 'PATCH', path: '/company', json: body }),
    },
    profile: {
      get: () => call({ method: 'GET', path: '/profile' }),
      putAnswers: (body) => call({ method: 'PUT', path: '/profile/answers', json: body }),
      generateCard: () => call({ method: 'POST', path: '/profile/card/generate' }),
      putCard: (body) => call({ method: 'PUT', path: '/profile/card', json: body }),
      versions: () => call({ method: 'GET', path: '/profile/versions' }),
      version: (v) => call({ method: 'GET', path: `/profile/versions/${v}` }),
    },
    uploads: {
      // Поля формы — паспорт v1.2.5, раздел 11: file, kind?, sheet?, header_row? (предпросмотр); file и column_mapping — JSON-строка ColumnMapping (загрузка).
      preview: (file, opts = {}) => {
        const form = new FormData();
        form.append('file', file);
        if (opts.kind) form.append('kind', opts.kind);
        if (opts.sheet) form.append('sheet', opts.sheet);
        if (opts.header_row) form.append('header_row', String(opts.header_row));
        return call({ method: 'POST', path: '/uploads/preview', form });
      },
      create: (file, mapping) => {
        const form = new FormData();
        form.append('file', file);
        form.append('column_mapping', JSON.stringify(mapping));
        return call({ method: 'POST', path: '/uploads', form });
      },
      list: () => call({ method: 'GET', path: '/uploads' }),
      get: (id) => call({ method: 'GET', path: `/uploads/${enc(id)}` }),
      delete: (id) => call({ method: 'DELETE', path: `/uploads/${enc(id)}` }),
    },
    data: { coverage: () => call({ method: 'GET', path: '/data/coverage' }) },
    categoryMap: {
      get: () => call({ method: 'GET', path: '/category-map' }),
      put: (entries) => call({ method: 'PUT', path: '/category-map', json: { entries } }),
    },
    indicators: {
      registry: () => call({ method: 'GET', path: '/indicators/registry' }),
      list: () => call({ method: 'GET', path: '/indicators' }),
    },
    // Паспорт v1.2.5, раздел 11: GET /forecast?key=<indicator_key>.
    forecast: { get: (key) => call({ method: 'GET', path: '/forecast', query: { key } }) },
    anomalies: {
      list: () => call({ method: 'GET', path: '/anomalies' }),
      seen: (id) => call({ method: 'POST', path: `/anomalies/${enc(id)}/seen` }),
    },
    diagnoses: {
      create: (body) => call({ method: 'POST', path: '/diagnoses', json: body }),
      list: () => call({ method: 'GET', path: '/diagnoses' }),
      get: (id) => call({ method: 'GET', path: `/diagnoses/${enc(id)}` }),
      report: (id) => call({ method: 'GET', path: `/diagnoses/${enc(id)}/report` }),
    },
    wheel: {
      list: () => call({ method: 'GET', path: '/wheel/snapshots' }),
      latest: () => call({ method: 'GET', path: '/wheel/snapshots/latest' }),
      get: (id) => call({ method: 'GET', path: `/wheel/snapshots/${enc(id)}` }),
      triz: (id) => call({ method: 'GET', path: `/wheel/snapshots/${enc(id)}/triz` }),
    },
    health: () => call({ method: 'GET', path: '/health' }),
  };
}
