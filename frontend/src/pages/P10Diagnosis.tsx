/**
 * P10. Выбор диагностики (Ч2): четыре типа проблем, нужные данные, доступность, запуск (POST /diagnoses).
 * Доступность выводится из GET /data/coverage (решение координатора): sales_drop — есть продажи;
 * profit_drop — продажи и деньги; cash_gap — деньги и начальный остаток; cost_growth — деньги.
 * Запуск отсюда, с главной и из отклонения: v1.2.4 — DiagnosisRequest.anomaly_id передаётся, если выбран месяц отклонения
 * (сервер проверяет совпадение месяца; Diagnosis.anomaly_id связывает диагностику с отклонением).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, Banknote, CheckCircle2, CloudUpload, FileSearch, PiggyBank, Receipt, TrendingDown, XCircle } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { api } from '../api';
import { qk, useAnomalies, useCoverage, useCurrency, useRegistry } from '../app/queries';
import type { BaselineKind, DataCoverage, DiagnosisSummary, ProblemType } from '../contracts/generated';
import { ASSESSMENT_LABELS, CASH_TARGET_LABEL, PROBLEMS, problemTitle } from '../contracts/labels';
import { Badge, Button, Card, EmptyState, ErrorState, Notice, PageHeader, Segmented, Select, Skeleton, cn } from '../design-system';
import { formatDateTime, formatMoneyShort, formatPct, formatPeriod, formatValue } from '../lib/format';
import { addMonthsP, monthsRange } from '../lib/periods';

/** Чего не хватает для диагностики (по DataCoverage); пусто — доступна. */
export function missingFor(type: ProblemType, cov: DataCoverage): string[] {
  const out: string[] = [];
  if ((type === 'sales_drop' || type === 'profit_drop') && !cov.sales) out.push('Загрузите продажи.');
  if (type !== 'sales_drop' && !cov.money) out.push('Загрузите движение денег.');
  if (type === 'cash_gap' && !cov.has_opening_balance) out.push('Укажите начальный остаток денег в настройках компании.');
  return out;
}

/** Месяцы, за которые можно запустить диагностику: есть данные и предыдущий месяц. */
export function periodsFor(type: ProblemType, cov: DataCoverage): string[] {
  const spans = [type !== 'cash_gap' && type !== 'cost_growth' ? cov.sales : null, type !== 'sales_drop' ? cov.money : null].filter((x): x is NonNullable<DataCoverage['sales']> => !!x);
  if (!spans.length) return [];
  const from = spans.map((x) => x.period_from).sort().at(-1)!;
  const to = spans.map((x) => x.period_to).sort()[0];
  return monthsRange(addMonthsP(from, 1), to);
}

const ICONS: Record<ProblemType, typeof TrendingDown> = {
  sales_drop: TrendingDown,
  profit_drop: PiggyBank,
  cash_gap: Banknote,
  cost_growth: Receipt,
};

export function P10Diagnosis() {
  const [params] = useSearchParams();
  const coverage = useCoverage();
  const history = useQuery({ queryKey: qk.diagnoses, queryFn: () => api.diagnoses.list() });
  const anomalies = useAnomalies();
  const registry = useRegistry();
  const currency = useCurrency();
  const navigate = useNavigate();
  const qc = useQueryClient();

  const [type, setType] = useState<ProblemType>((params.get('type') as ProblemType) || 'sales_drop');
  const [period, setPeriod] = useState<string>(params.get('period') ?? '');
  const [baseline, setBaseline] = useState<BaselineKind>('prev_period');
  const [useProfile, setUseProfile] = useState(true);
  const anomalyId = params.get('anomaly');
  const settingsRef = useRef<HTMLDivElement>(null);
  const choose = (p: ProblemType) => {
    setType(p);
    // На узком экране параметры ниже карточек — показываем их сразу.
    if (window.matchMedia?.('(max-width: 1279px)').matches) settingsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };
  const anomaly = anomalies.data?.find((a) => a.anomaly_id === anomalyId);

  const cov = coverage.data;
  const missing = cov ? missingFor(type, cov) : [];
  const periods = cov && !missing.length ? periodsFor(type, cov) : [];
  const effectivePeriod = periods.includes(period) ? period : periods[periods.length - 1] ?? '';
  // Нужен тот же месяц год назад.
  const yoyPossible = !!effectivePeriod && periods.length > 0 && addMonthsP(effectivePeriod, -12) >= addMonthsP(periods[0], -1);
  const anomalyReg = anomaly ? registry.data?.get(anomaly.indicator_key) : undefined;

  useEffect(() => {
    if (!yoyPossible && baseline === 'same_period_last_year') setBaseline('prev_period');
  }, [yoyPossible, baseline]);

  // Связь с отклонением передаётся, только пока выбран его месяц.
  const linkedAnomaly = anomaly && anomaly.period === effectivePeriod ? anomaly.anomaly_id : undefined;
  const run = useMutation({
    mutationFn: () =>
      api.diagnoses.create({ problem_type: type, period: effectivePeriod, baseline_kind: baseline, use_profile: useProfile, ...(linkedAnomaly ? { anomaly_id: linkedAnomaly } : {}) }),
    onSuccess: (d) => {
      qc.setQueryData(qk.diagnosis(d.diagnosis_id), d);
      qc.invalidateQueries({ queryKey: qk.diagnoses });
      navigate(`/diagnosis/${d.diagnosis_id}`);
    },
  });

  return (
    <>
      <PageHeader
        title="Диагностика"
        subtitle="Выберите проблему — система покажет, где и насколько ухудшился показатель, и предложит гипотезы. Причину она не утверждает."
      />

      {anomaly && (
        <Notice tone="warning" className="mb-5" title={`Запуск по отклонению: ${anomalyReg?.name_ru ?? anomaly.indicator_key}, ${formatPeriod(anomaly.period)}`}>
          Факт {formatValue(anomaly.actual, anomalyReg?.unit ?? 'money', currency)} при ожидаемом {formatValue(anomaly.expected_low, anomalyReg?.unit ?? 'money', currency)} — {formatValue(anomaly.expected_high, anomalyReg?.unit ?? 'money', currency)}.
          {!linkedAnomaly && effectivePeriod && ` Выбран другой месяц (${formatPeriod(effectivePeriod)}) — диагностика не будет связана с этим отклонением.`}
        </Notice>
      )}

      {coverage.isPending ? (
        <div className="grid gap-3 sm:grid-cols-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-36" />)}</div>
      ) : coverage.isError ? (
        <Card><ErrorState message={coverage.error.message} onRetry={() => coverage.refetch()} /></Card>
      ) : (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,380px)]">
          <div role="radiogroup" aria-label="Тип проблемы" className="grid content-start gap-3 sm:grid-cols-2">
            {PROBLEMS.map((p) => {
              const available = missingFor(p.id, coverage.data).length === 0;
              const sel = p.id === type;
              const Icon = ICONS[p.id];
              return (
                <button
                  key={p.id}
                  type="button"
                  role="radio"
                  aria-checked={sel}
                  onClick={() => choose(p.id)}
                  className={cn(
                    'glass flex flex-col gap-2 rounded-[var(--radius-lg)] p-4 text-left transition-colors sm:p-5',
                    sel ? 'border-cyan shadow-[var(--shadow-glow)]' : 'hover:border-line-strong',
                  )}
                >
                  <span className="flex items-start justify-between gap-2">
                    <span className={cn('grid size-10 place-items-center rounded-[10px]', sel ? 'bg-cyan text-[#00242c]' : 'bg-cyan-soft text-cyan-bright')}>
                      <Icon className="size-5" aria-hidden />
                    </span>
                    {available ? (
                      <Badge tone="positive" icon={<CheckCircle2 className="size-3" />}>Доступна</Badge>
                    ) : (
                      <Badge tone="neutral" icon={<XCircle className="size-3" />}>Мало данных</Badge>
                    )}
                  </span>
                  <span className="text-h2 font-semibold text-ink">{p.title}</span>
                  <span className="text-body text-ink-2">{p.question}</span>
                  <span className="text-caption text-ink-3">Нужны данные: {p.needs}</span>
                </button>
              );
            })}
          </div>

          <div ref={settingsRef} className="scroll-mt-20">
          <Card title={problemTitle(type)} subtitle="Параметры анализа">
            {missing.length > 0 ? (
              <>
                <Notice tone="warning" title="Недостаточно данных для этой диагностики">
                  <ul className="mt-1 list-disc pl-4">
                    {missing.map((m) => <li key={m}>{m}</li>)}
                  </ul>
                </Notice>
                {missing.some((m) => m.startsWith('Загрузите')) ? (
                  <Link to="/import" className="mt-4 block"><Button block icon={<CloudUpload className="size-4" />}>Загрузить данные</Button></Link>
                ) : (
                  <Link to="/settings/company" className="mt-4 block"><Button block variant="secondary">Указать начальный остаток</Button></Link>
                )}
              </>
            ) : periods.length === 0 ? (
              <Notice tone="warning" title="Мало истории">Нужно хотя бы два месяца данных: выбранный и предыдущий для сравнения.</Notice>
            ) : (
              <div className="flex flex-col gap-4">
                <label className="flex flex-col gap-1.5 text-[13px] font-medium text-ink">
                  Период анализа
                  <Select value={effectivePeriod} onChange={(e) => setPeriod(e.target.value)}>
                    {[...periods].reverse().map((p) => <option key={p} value={p}>{formatPeriod(p)}</option>)}
                  </Select>
                </label>
                <div className="flex flex-col gap-1.5">
                  <span className="text-[13px] font-medium text-ink">С чем сравнить</span>
                  <Segmented
                    label="Базовый период"
                    value={baseline}
                    onChange={(v) => (v === 'same_period_last_year' && !yoyPossible ? null : setBaseline(v))}
                    options={[
                      { value: 'prev_period', label: 'Пред. месяц' },
                      { value: 'same_period_last_year', label: 'Год назад' },
                    ]}
                  />
                  {!yoyPossible && <span className="text-caption text-ink-3">Сравнение с прошлым годом недоступно: нет данных за тот же месяц год назад.</span>}
                </div>
                <label className="flex items-start gap-2.5 text-body text-ink-2">
                  <input type="checkbox" checked={useProfile} onChange={(e) => setUseProfile(e.target.checked)} className="mt-0.5 size-4 accent-[var(--color-cyan)]" />
                  <span>
                    Учитывать профиль бизнеса
                    <span className="block text-caption text-ink-3">Анкета помогает выбрать разрезы, сезонность и гипотезы. Без профиля отчёт строится только по данным.</span>
                  </span>
                </label>
                {run.isError && <Notice tone="danger" title="Диагностика не выполнена">{run.error.message}</Notice>}
                <Button size="lg" loading={run.isPending} iconRight={<ArrowRight className="size-4" />} onClick={() => run.mutate()}>
                  {run.isPending ? 'Считаем…' : 'Запустить диагностику'}
                </Button>
                <p className="text-caption text-ink-3">Числа считает система. Языковая модель только формулирует выводы и не получает названия клиентов, товаров и контрагентов.</p>
              </div>
            )}
          </Card>
          </div>
        </div>
      )}

      <Card className="mt-5" icon={<FileSearch className="size-[18px]" />} title="Прошлые отчёты">
        {history.isPending ? (
          <Skeleton className="h-16" />
        ) : history.isError ? (
          <ErrorState message={history.error.message} onRetry={() => history.refetch()} className="py-4" />
        ) : history.data.length === 0 ? (
          <EmptyState title="Отчётов пока нет" message="Запущенные диагностики сохранятся здесь." className="py-6" />
        ) : (
          <ul className="flex flex-col divide-y divide-white/[0.06]">
            {history.data.map((d) => (
              <HistoryRow key={d.diagnosis_id} d={d} currency={currency} />
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}

function HistoryRow({ d, currency }: { d: DiagnosisSummary; currency: Parameters<typeof formatMoneyShort>[1] }) {
  const h = d.headline;
  return (
    <li>
      <Link to={`/diagnosis/${d.diagnosis_id}`} className="flex flex-wrap items-center justify-between gap-2 py-3 hover:text-cyan-bright">
        <span className="min-w-0">
          <span className="font-semibold text-ink">{problemTitle(d.problem_type)}</span>
          <span className="ml-2 text-body text-ink-2">
            {formatPeriod(d.period)} · {d.baseline_kind === 'prev_period' ? 'к прошлому месяцу' : 'к тому же месяцу год назад'}
          </span>
          <span className="tnum mt-0.5 block text-caption text-ink-3">
            {/* v1.2.5: для cash_gap — decomposition_target, та же величина и подпись, что в отчёте Ч9. */}
            {d.problem_type === 'cash_gap' && d.decomposition_target !== undefined ? (
              <>
                {CASH_TARGET_LABEL}: {formatMoneyShort(d.decomposition_target, currency, { sign: true })}
              </>
            ) : (
              <>
                Изменение: {formatMoneyShort(h.change_abs, currency, { sign: true })}
                {h.change_pct !== null ? ` (${formatPct(h.change_pct, { sign: true })})` : ''}
              </>
            )}
          </span>
        </span>
        <span className="flex flex-wrap items-center gap-2 text-caption text-ink-3">
          {d.status && <Badge tone={d.status === 'confirmed' ? 'danger' : d.status === 'no_deterioration' ? 'positive' : 'neutral'}>{ASSESSMENT_LABELS[d.status]}</Badge>}
          {formatDateTime(d.created_at)}
          {d.trigger === 'auto' ? ' · найдено системой' : ''}
        </span>
      </Link>
    </li>
  );
}
