/**
 * Транспорт запросов: настоящий HTTP (fetch, JWT в httpOnly-cookie) или моки.
 * Страницы о транспорте не знают: они вызывают функции из src/api/client.ts.
 */
import type { ApiError } from '../contracts/generated';
import { API_PREFIX, type Method } from './routes';

export interface ApiRequest {
  method: Method;
  /** Путь без префикса /api/v1, например /uploads/123. */
  path: string;
  query?: Record<string, string | number | boolean | undefined>;
  json?: unknown;
  form?: FormData;
}

export interface ApiResponse {
  status: number;
  body: unknown;
}

export type Transport = (req: ApiRequest) => Promise<ApiResponse>;

type ErrorCode = ApiError['error']['code'];

/** Ошибка API в формате ApiError; code — из закрытого реестра (паспорт, раздел 12). */
export class ApiRequestError extends Error {
  readonly code: ErrorCode | 'network_error';
  readonly status: number;
  readonly details?: Record<string, unknown>;
  constructor(status: number, code: ErrorCode | 'network_error', message_ru: string, details?: Record<string, unknown>) {
    super(message_ru);
    this.status = status;
    this.code = code;
    this.details = details;
  }
  /** Поле формы, к которому относится ошибка (ApiError.details.field, раздел 11 v1.2.5; путь через точку: mapping.amount, answers.q03_channels). */
  get field(): string | undefined {
    const f = this.details?.field;
    return typeof f === 'string' ? f : undefined;
  }
}

export function buildQuery(query?: ApiRequest['query']): string {
  if (!query) return '';
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined) p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : '';
}

const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? '';

export const httpTransport: Transport = async (req) => {
  let res: Response;
  try {
    res = await fetch(`${BASE}${API_PREFIX}${req.path}${buildQuery(req.query)}`, {
      method: req.method,
      credentials: 'include',
      headers: req.json !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: req.form ?? (req.json !== undefined ? JSON.stringify(req.json) : undefined),
    });
  } catch {
    throw new ApiRequestError(0, 'network_error', 'Нет связи с сервером. Проверьте подключение и повторите.');
  }
  const text = res.status === 204 ? '' : await res.text();
  let body: unknown = undefined;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }
  return { status: res.status, body };
};
