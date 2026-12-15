/**
 * Пять демо-наборов — настоящие выходы модулей из mock_data_v1.2.3 (сборка 09.12.2026):
 * Ч4 (company, business_profile), Ч7 v3.2 (indicators, anomalies, forecasts), Ч6 (uploads),
 * Ч17 (wheel_snapshots, wheel_preliminary), Ч8 v1.2.4 (diagnoses), Ч9 (reports).
 * Каждый объект проверен координатором схемами v1.2.3 и проходит v1.2.4 (совместимость сохранена).
 * Файлы лежат в ./data/<набор>/ без изменений и подгружаются лениво — отдельным чанком на набор.
 *
 * Данные покрывают 2024-01…2026-10 во всех пяти наборах, поэтому синтетика для демо-компаний не нужна:
 * «модули» src/mocks/engine считают только месяцы, которые пользователь загрузит сверх данных, и данные новых пользователей.
 */
import triz from '@contracts/examples/triz_hypothesis.example.json';
import type {
  Anomaly,
  BusinessProfile,
  Company,
  Diagnosis,
  Forecast,
  Indicator,
  Report,
  TrizHypothesis,
  UploadReport,
  WheelSnapshot,
} from '../../contracts/generated';
import { uuidFrom } from '../util';

export type DatasetId = 'coffee' | 'cosmetics' | 'stroymat' | 'mebel' | 'agency';

export const DATASETS: { id: DatasetId; label: string }[] = [
  { id: 'coffee', label: 'Кофейня · падение продаж (август 2026)' },
  { id: 'cosmetics', label: 'Косметика · падение продаж (сентябрь 2026)' },
  { id: 'stroymat', label: 'Стройматериалы · падение прибыли (июнь 2026)' },
  { id: 'mebel', label: 'Мебель · рост расходов (май 2026)' },
  { id: 'agency', label: 'Агентство · нехватка денег (сентябрь 2026 к 2025)' },
];

export interface Dataset {
  id: DatasetId;
  company: Company;
  profile: BusinessProfile;
  indicators: Indicator[];
  anomalies: Anomaly[];
  forecasts: Forecast[];
  uploads: UploadReport[];
  snapshots: WheelSnapshot[];
  preliminary: WheelSnapshot;
  diagnoses: Diagnosis[];
  reports: Report[];
}

const FILES = ['company', 'business_profile', 'indicators', 'anomalies', 'forecasts', 'uploads', 'wheel_snapshots', 'wheel_preliminary', 'diagnoses', 'reports'] as const;
const loaders = import.meta.glob<{ default: unknown }>('./data/*/*.json');

const cache = new Map<DatasetId, Dataset>();

export function isDatasetId(v: unknown): v is DatasetId {
  return DATASETS.some((d) => d.id === v);
}

/** Набор после загрузки (синхронно); до loadDataset — ошибка. */
export function datasetSync(id: DatasetId): Dataset {
  const d = cache.get(id);
  if (!d) throw new Error(`Набор ${id} ещё не загружен`);
  return d;
}

export async function loadDataset(id: DatasetId): Promise<Dataset> {
  const hit = cache.get(id);
  if (hit) return hit;
  const raw = Object.fromEntries(
    await Promise.all(
      FILES.map(async (f) => {
        const load = loaders[`./data/${id}/${f}.json`];
        if (!load) throw new Error(`Нет файла ${id}/${f}.json`);
        return [f, (await load()).default] as const;
      }),
    ),
  ) as Record<(typeof FILES)[number], unknown>;
  const d: Dataset = {
    id,
    company: raw.company as Company,
    profile: raw.business_profile as BusinessProfile,
    indicators: raw.indicators as Indicator[],
    anomalies: raw.anomalies as Anomaly[],
    forecasts: raw.forecasts as Forecast[],
    uploads: raw.uploads as UploadReport[],
    snapshots: raw.wheel_snapshots as WheelSnapshot[],
    preliminary: raw.wheel_preliminary as WheelSnapshot,
    diagnoses: raw.diagnoses as Diagnosis[],
    reports: raw.reports as Report[],
  };
  cache.set(id, d);
  return d;
}

/**
 * ТРИЗ-гипотез в данных нет (Ч18 не сделан): по указанию координатора — пример из contracts/examples,
 * привязанный к последнему полному снимку набора.
 */
export function exampleTriz(snapshot: WheelSnapshot): TrizHypothesis[] {
  return [{ ...(triz as TrizHypothesis), id: uuidFrom(`triz:${snapshot.snapshot_id}`), snapshot_id: snapshot.snapshot_id, created_at: snapshot.created_at }];
}
