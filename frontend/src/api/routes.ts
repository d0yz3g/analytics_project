/**
 * Таблица API строго по разделу 11 паспорта v1.2.3 (префикс /api/v1, компания — по токену).
 * Для каждого пути: метод, тело запроса (схема из /contracts) и схема ответа по коду статуса.
 * Таблицу используют клиент (src/api/client.ts), моки (src/mocks/server.ts) и тест,
 * который сверяет каждый ответ мок-API со схемами Ajv.
 */
export type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

export interface RouteSpec {
  id: string;
  method: Method;
  /** Путь из паспорта; параметры в фигурных скобках. */
  path: string;
  /** Схема тела запроса (JSON). multipart — файл и поля формы. */
  request?: string | 'multipart';
  /** Код успешного ответа → схема тела (null — без тела); array — массив элементов этой схемы. */
  responses: Record<number, { schema: string | null; array?: boolean }>;
}

const R = (schema: string | null, array = false) => ({ schema, array });
const REQ = (def: string) => `api_requests.schema.json#/$defs/${def}`;
const SUM = (def: string) => `api_summaries.schema.json#/$defs/${def}`;

export const API_PREFIX = '/api/v1';
export const ERROR_SCHEMA = 'api_error.schema.json';

export const ROUTES: RouteSpec[] = [
  { id: 'auth.register', method: 'POST', path: '/auth/register', request: REQ('RegisterRequest'), responses: { 201: R('user.schema.json') } },
  { id: 'auth.login', method: 'POST', path: '/auth/login', request: REQ('LoginRequest'), responses: { 200: R('user.schema.json') } },
  { id: 'auth.logout', method: 'POST', path: '/auth/logout', responses: { 204: R(null) } },
  { id: 'auth.me', method: 'GET', path: '/auth/me', responses: { 200: R('user.schema.json') } },
  { id: 'account.delete', method: 'DELETE', path: '/account', responses: { 204: R(null) } },

  { id: 'company.create', method: 'POST', path: '/company', request: REQ('CompanyCreate'), responses: { 201: R('company.schema.json') } },
  { id: 'company.get', method: 'GET', path: '/company', responses: { 200: R('company.schema.json') } },
  { id: 'company.update', method: 'PATCH', path: '/company', request: REQ('CompanyUpdate'), responses: { 200: R('company.schema.json') } },

  { id: 'profile.get', method: 'GET', path: '/profile', responses: { 200: R('business_profile.schema.json') } },
  { id: 'profile.answers', method: 'PUT', path: '/profile/answers', request: REQ('ProfileAnswersUpdate'), responses: { 200: R('business_profile.schema.json') } },
  { id: 'profile.card.generate', method: 'POST', path: '/profile/card/generate', responses: { 200: R(SUM('CardProposal')) } },
  { id: 'profile.card', method: 'PUT', path: '/profile/card', request: REQ('ProfileCardUpdate'), responses: { 200: R('business_profile.schema.json') } },
  { id: 'profile.versions', method: 'GET', path: '/profile/versions', responses: { 200: R(SUM('ProfileVersionSummary'), true) } },
  { id: 'profile.version', method: 'GET', path: '/profile/versions/{version}', responses: { 200: R('business_profile.schema.json') } },

  { id: 'uploads.preview', method: 'POST', path: '/uploads/preview', request: 'multipart', responses: { 200: R('upload_preview.schema.json') } },
  {
    id: 'uploads.create',
    method: 'POST',
    path: '/uploads',
    request: 'multipart',
    responses: { 202: R('upload_report.schema.json'), 200: R('upload_report.schema.json') },
  },
  { id: 'uploads.list', method: 'GET', path: '/uploads', responses: { 200: R('upload_report.schema.json', true) } },
  { id: 'uploads.get', method: 'GET', path: '/uploads/{upload_id}', responses: { 200: R('upload_report.schema.json') } },
  { id: 'uploads.delete', method: 'DELETE', path: '/uploads/{upload_id}', responses: { 204: R(null) } },
  { id: 'data.coverage', method: 'GET', path: '/data/coverage', responses: { 200: R('data_coverage.schema.json') } },
  { id: 'categoryMap.get', method: 'GET', path: '/category-map', responses: { 200: R('category_map_entry.schema.json', true) } },
  { id: 'categoryMap.put', method: 'PUT', path: '/category-map', request: REQ('CategoryMapUpdate'), responses: { 200: R('category_map_entry.schema.json', true) } },

  { id: 'indicators.registry', method: 'GET', path: '/indicators/registry', responses: { 200: R('indicator_registry_item.schema.json', true) } },
  { id: 'indicators.list', method: 'GET', path: '/indicators', responses: { 200: R('indicator.schema.json', true) } },
  { id: 'forecast.get', method: 'GET', path: '/forecast', responses: { 200: R('forecast.schema.json') } },
  { id: 'anomalies.list', method: 'GET', path: '/anomalies', responses: { 200: R('anomaly.schema.json', true) } },
  { id: 'anomalies.seen', method: 'POST', path: '/anomalies/{anomaly_id}/seen', responses: { 204: R(null) } },

  { id: 'diagnoses.create', method: 'POST', path: '/diagnoses', request: REQ('DiagnosisRequest'), responses: { 201: R('diagnosis.schema.json') } },
  { id: 'diagnoses.list', method: 'GET', path: '/diagnoses', responses: { 200: R(SUM('DiagnosisSummary'), true) } },
  { id: 'diagnoses.get', method: 'GET', path: '/diagnoses/{diagnosis_id}', responses: { 200: R('diagnosis.schema.json') } },
  { id: 'diagnoses.report', method: 'GET', path: '/diagnoses/{diagnosis_id}/report', responses: { 200: R('report.schema.json') } },

  { id: 'wheel.list', method: 'GET', path: '/wheel/snapshots', responses: { 200: R(SUM('WheelSnapshotSummary'), true) } },
  { id: 'wheel.latest', method: 'GET', path: '/wheel/snapshots/latest', responses: { 200: R('wheel_snapshot.schema.json') } },
  { id: 'wheel.get', method: 'GET', path: '/wheel/snapshots/{snapshot_id}', responses: { 200: R('wheel_snapshot.schema.json') } },
  { id: 'wheel.triz', method: 'GET', path: '/wheel/snapshots/{snapshot_id}/triz', responses: { 200: R('triz_hypothesis.schema.json', true) } },

  { id: 'health', method: 'GET', path: '/health', responses: { 200: R(null) } },
];

/** Подбор маршрута по методу и пути (без префикса). Точные пути важнее шаблонов (/wheel/snapshots/latest). */
export function matchRoute(method: string, path: string): { route: RouteSpec; params: Record<string, string> } | null {
  const segs = path.split('/').filter(Boolean);
  let best: { route: RouteSpec; params: Record<string, string>; score: number } | null = null;
  for (const route of ROUTES) {
    if (route.method !== method) continue;
    const rs = route.path.split('/').filter(Boolean);
    if (rs.length !== segs.length) continue;
    const params: Record<string, string> = {};
    let score = 0;
    let ok = true;
    for (let i = 0; i < rs.length; i++) {
      const m = rs[i].match(/^\{(\w+)\}$/);
      if (m) params[m[1]] = decodeURIComponent(segs[i]);
      else if (rs[i] === segs[i]) score++;
      else {
        ok = false;
        break;
      }
    }
    if (ok && (!best || score > best.score)) best = { route, params, score };
  }
  return best ? { route: best.route, params: best.params } : null;
}
