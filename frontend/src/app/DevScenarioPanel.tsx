/**
 * Панель моков (только в режиме разработки и при API на моках): демо-компания из пяти наборов
 * (те же компании, что в эталонных диагностиках Ч8), сценарии состояний и сброс данных.
 */
import { useQueryClient } from '@tanstack/react-query';
import { FlaskConical } from 'lucide-react';
import { useState } from 'react';
import { API_MODE } from '../api';
import { cn } from '../design-system';
import { DATASETS, type DatasetId } from '../mocks/datasets';
import { getDatasetId, resetDb, setDatasetId } from '../mocks/db';
import { getScenario, SCENARIOS, setScenario, type MockScenario } from '../mocks/scenario';

export function DevScenarioPanel() {
  const [open, setOpen] = useState(false);
  const [current, setCurrent] = useState<MockScenario>(getScenario());
  const [dataset, setDataset] = useState<DatasetId>(getDatasetId());
  const qc = useQueryClient();
  if (!import.meta.env.DEV || API_MODE !== 'mock') return null;

  return (
    // Над зоной нижних панелей действий (P13). На телефоне скрыта — там сценарий задаётся ?mock=.
    <div className="fixed right-4 bottom-24 z-50 hidden flex-col-reverse items-end gap-2 sm:flex">
      {open && (
        <div className="glass w-72 rounded-[var(--radius-md)] p-3 text-body">
          <p className="label-caps mb-2">Демо-компания</p>
          <select
            aria-label="Набор данных демо-компании"
            value={dataset}
            onChange={(e) => {
              const id = e.target.value as DatasetId;
              setDataset(id);
              setDatasetId(id);
              resetDb({ loginDemo: true });
              qc.clear();
              window.location.assign('/dashboard');
            }}
            className="mb-1 w-full rounded-[8px] border border-line bg-inset px-2 py-1.5 text-ink"
          >
            {DATASETS.map((d) => (
              <option key={d.id} value={d.id}>{d.label}</option>
            ))}
          </select>
          <p className="mb-3 text-caption text-ink-3">Смена набора сбрасывает моки и входит под демо-учёткой.</p>
          <p className="label-caps mb-2">Сценарий моков</p>
          <div className="flex flex-col gap-1">
            {SCENARIOS.map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => {
                  setScenario(s.id);
                  setCurrent(s.id);
                  qc.invalidateQueries();
                }}
                className={cn('rounded-[8px] px-2.5 py-1.5 text-left', current === s.id ? 'bg-cyan-soft text-cyan-bright' : 'text-ink-2 hover:bg-white/5')}
              >
                {s.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => {
              resetDb();
              qc.clear();
              window.location.assign('/login');
            }}
            className="mt-2 w-full rounded-[8px] border border-line px-2.5 py-1.5 text-ink-3 hover:text-ink"
          >
            Сбросить моковые данные
          </button>
        </div>
      )}
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-label="Панель моков"
        title="Панель моков"
        className={cn(
          'grid size-9 place-items-center rounded-full border border-line bg-sidebar/90 text-ink-3 opacity-70 shadow-lg backdrop-blur hover:text-ink hover:opacity-100',
          current !== 'normal' && 'border-warning/60 text-warning',
        )}
      >
        <FlaskConical className="size-[18px]" />
      </button>
    </div>
  );
}
