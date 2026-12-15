/**
 * Точка выбора транспорта. VITE_API_MODE=http — настоящий бэкенд (/api/v1), иначе моки.
 * Страницы работают только с объектом api и не знают, откуда данные.
 */
import type { Company, User } from '../contracts/generated';
import { mockTransport } from '../mocks/server';
import { createClient } from './client';
import { ApiRequestError, httpTransport } from './transport';

export const API_MODE: 'http' | 'mock' = import.meta.env.VITE_API_MODE === 'http' ? 'http' : 'mock';

export const api = createClient(API_MODE === 'http' ? httpTransport : mockTransport);

export interface Session {
  user: User;
  company: Company | null;
}

/** Сессия: GET /auth/me, затем GET /company, если компания создана. 401 — не вошёл. */
export async function loadSession(): Promise<Session | null> {
  let user: User;
  try {
    user = await api.auth.me();
  } catch (e) {
    if (e instanceof ApiRequestError && e.status === 401) return null;
    throw e;
  }
  const company = user.has_company ? await api.company.get() : null;
  return { user, company };
}

export { ApiRequestError } from './transport';
export type { ApiClient } from './client';
