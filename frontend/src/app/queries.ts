/** Запросы TanStack Query поверх клиента API. Ключи кэша и общие хуки страниц. */
import { useQuery } from '@tanstack/react-query';
import { api, ApiRequestError, loadSession } from '../api';
import type { IndicatorKey, IndicatorRegistryItem } from '../contracts/generated';

export const qk = {
  session: ['session'] as const,
  profile: ['profile'] as const,
  versions: ['profile-versions'] as const,
  version: (v: number) => ['profile-version', v] as const,
  coverage: ['data-coverage'] as const,
  registry: ['indicator-registry'] as const,
  indicators: ['indicators'] as const,
  anomalies: ['anomalies'] as const,
  forecast: (key: string) => ['forecast', key] as const,
  uploads: ['uploads'] as const,
  upload: (id: string) => ['upload', id] as const,
  categoryMap: ['category-map'] as const,
  wheelList: ['wheel-snapshots'] as const,
  wheel: (id: string | undefined) => ['wheel', id ?? 'latest'] as const,
  triz: (id: string) => ['triz', id] as const,
  diagnoses: ['diagnoses'] as const,
  diagnosis: (id: string) => ['diagnosis', id] as const,
  report: (id: string) => ['report', id] as const,
};

/** Ключи, которые меняются после загрузки или удаления данных (пересчёт показателей, новое колесо). */
export const DATA_DEPENDENT = ['data-coverage', 'indicators', 'anomalies', 'forecast', 'uploads', 'category-map', 'wheel-snapshots', 'wheel', 'triz'];

export function useSession() {
  return useQuery({ queryKey: qk.session, queryFn: loadSession });
}

/** Текущая версия профиля; null — анкета ещё не начата (404). */
export function useProfile(enabled = true) {
  return useQuery({
    queryKey: qk.profile,
    enabled,
    queryFn: async () => {
      try {
        return await api.profile.get();
      } catch (e) {
        if (e instanceof ApiRequestError && e.status === 404) return null;
        throw e;
      }
    },
  });
}

export function useCoverage() {
  return useQuery({ queryKey: qk.coverage, queryFn: () => api.data.coverage() });
}

/** Реестр показателей: имена, единицы, better, formula_ru — из GET /indicators/registry. */
export function useRegistry() {
  return useQuery({
    queryKey: qk.registry,
    queryFn: () => api.indicators.registry(),
    staleTime: Infinity,
    select: (items) => new Map<string, IndicatorRegistryItem>(items.map((i) => [i.key, i])),
  });
}

export function useIndicators() {
  return useQuery({ queryKey: qk.indicators, queryFn: () => api.indicators.list() });
}

export function useAnomalies() {
  return useQuery({ queryKey: qk.anomalies, queryFn: () => api.anomalies.list() });
}

/** Прогноз; null — недостаточно истории (not_enough_data), это не ошибка. */
export function useForecast(key: IndicatorKey, enabled = true) {
  return useQuery({
    queryKey: qk.forecast(key),
    enabled,
    queryFn: async () => {
      try {
        return await api.forecast.get(key);
      } catch (e) {
        if (e instanceof ApiRequestError && e.code === 'not_enough_data') return null;
        throw e;
      }
    },
  });
}

export function useUploads() {
  return useQuery({ queryKey: qk.uploads, queryFn: () => api.uploads.list() });
}

export function useCurrency() {
  return useSession().data?.company?.currency ?? 'KZT';
}
