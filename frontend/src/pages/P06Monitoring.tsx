/**
 * P06. Мониторинг (Ч2): выбор периода, направления (финансы — углублённо; продажи, клиенты,
 * операции — базовые), 29 показателей реестра (GET /indicators/registry: имя, единица, better,
 * formula_ru как подсказка), график, сравнение периодов, отклонения по группам R20, прогноз (Forecast).
 * Показатель без данных — «Недостаточно данных», не ноль. Неполный месяц помечается.
 */
import { CalendarClock, CloudUpload, Sigma } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { useAnomalies, useCoverage, useCurrency, useForecast, useIndicators, useRegistry } from '../app/queries';
import type { Anomaly, Currency, DataCoverage, IndicatorKey } from '../contracts/generated';
import { MODULES, methodLabel, type IndicatorModule } from '../contracts/labels';
import {
  Button,
  Card,
  DeltaBadge,
  EmptyState,
  ErrorState,
  InsufficientData,
  Notice,
  PageHeader,
  Segmented,
  Select,
  Skeleton,
  Sparkline,
  TrendChart,
  cn,
  type TrendPoint,
} from '../design-system';
import { formatDelta, formatInt, formatMoneyShort, formatPct, formatPeriod, formatPp, formatValue } from '../lib/format';
import { IndicatorIndex, anomalyKind, changeOf, deltaText, directionOf, trendOf, windowTo, type AnomalyKind, type Registry } from '../lib/indicators';
import { AnomalyList, splitAnomalies } from './AnomalyList';

/** Почему показатель не рассчитан — по DataCoverage и формуле. */
function missingReason(key: string, module: IndicatorModule, cov: DataCoverage | undefined): string {
  if (['cash_balance', 'months_of_cash'].includes(key) && cov && !cov.has_opening_balance) return 'нужен начальный остаток денег (настройки компании)';
  if (module === 'customers') return cov?.sales ? 'нужен столбец «Клиент» в продажах' : 'нужны продажи с клиентами';
  if (module === 'sales') return 'нужны продажи';
  if (key === 'top_supplier_share_pct') return 'нужны платежи поставщикам с контрагентом';
  if (['revenue_volatility_pct', 'fixed_cost_share_pct'].includes(key)) return 'нужно не меньше 6 месяцев данных';
  if (!cov?.money) return 'нужно движение денег';
  if (!cov?.sales) return 'нужны продажи';
  return 'не рассчитан по формуле (например, выручка ≤ 0)';
}

export function P06Monitoring() {
  const coverage = useCoverage();
  const indicators = useIndicators();
  const registry = useRegistry();
  const anomalies = useAnomalies();
  const currency = useCurrency();
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const idx = useMemo(() => new IndicatorIndex(indicators.data ?? []), [indicators.data]);
  const items = useMemo(() => [...(registry.data?.values() ?? [])], [registry.data]);

  const keyParam = params.get('key');
  const [moduleSel, setModule] = useState<IndicatorModule | null>(null);
  const module: IndicatorModule = moduleSel ?? (keyParam ? registry.data?.get(keyParam)?.module : undefined) ?? 'finance';
  const selectedKey = keyParam && registry.data?.get(keyParam)?.module === module ? keyParam : items.find((r) => r.module === module && idx.has(r.key))?.key ?? null;
  const period = params.get('period') && idx.periods.includes(params.get('period')!) ? params.get('period')! : idx.latestComplete;
  const [range, setRange] = useState<'12' | '24'>('12');
  const [kind, setKind] = useState<AnomalyKind>('alarm');

  useEffect(() => {
    if (location.hash === '#anomalies') document.getElementById('anomalies')?.scrollIntoView({ block: 'start' });
  }, [location.hash, anomalies.data]);

  const set = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) (v === null ? next.delete(k) : next.set(k, v));
    setParams(next, { replace: true });
  };

  if (coverage.isPending || indicators.isPending || registry.isPending) return <><PageHeader title="Мониторинг" /><Skeleton className="h-96" /></>;
  if (coverage.isError || indicators.isError || registry.isError)
    return <Card><ErrorState message={(coverage.error ?? indicators.error ?? registry.error)?.message} onRetry={() => { coverage.refetch(); indicators.refetch(); registry.refetch(); }} /></Card>;
  if (!coverage.data.sales && !coverage.data.money)
    return (
      <>
        <PageHeader title="Мониторинг" />
        <Card>
          <EmptyState icon={CloudUpload} title="Нет данных для мониторинга" message="Загрузите продажи или движение денег — здесь появятся показатели и их динамика." action={<Link to="/import"><Button icon={<CloudUpload className="size-4" />}>Загрузить данные</Button></Link>} />
        </Card>
      </>
    );
  if (!period) return <Card><EmptyState title="Показатели ещё не рассчитаны" /></Card>;

  const moduleKeys = items.filter((r) => r.module === module);
  const shortHistory = coverage.data.history_months < 13;
  const groups = splitAnomalies(anomalies.data ?? [], registry.data);
  const filtered = groups[kind];
  const incomplete = idx.isIncomplete(period);

  return (
    <>
      <PageHeader title="Мониторинг" subtitle="Показатели по месяцам, сравнение периодов, отклонения и простой прогноз." />

      <div className="mb-5 flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
          <div className="min-w-max">
            <Segmented
              label="Направление"
              value={module}
              onChange={(m) => {
                setModule(m);
                set({ key: null });
              }}
              // Число показателей направления — из реестра (29 ключей).
              options={MODULES.map((m) => ({ value: m.id, label: m.label }))}
            />
          </div>
        </div>
        <label className="flex items-center gap-2 text-body text-ink-2">
          Период
          <Select value={period} onChange={(e) => set({ period: e.target.value })} className="h-9 w-auto min-w-44" aria-label="Период">
            {[...idx.periods].reverse().map((p) => <option key={p} value={p}>{formatPeriod(p)}{idx.isIncomplete(p) ? ' (неполный)' : ''}</option>)}
          </Select>
        </label>
      </div>
      {incomplete && (
        <Notice tone="info" className="mb-5" title={`${formatPeriod(period)} — месяц неполный`}>
          Данные обрываются раньше конца месяца: значения показаны, но сравнение с прошлым месяцем ещё не показательно, отклонения за этот месяц не ищутся.
        </Notice>
      )}
      <p className="-mt-3 mb-4 text-caption text-ink-3">{MODULES.find((m) => m.id === module)!.label}: {MODULES.find((m) => m.id === module)!.depth}</p>

      {shortHistory && (
        <Notice tone="info" className="mb-5" title={`Истории ${formatInt(coverage.data.history_months)} мес. — меньше 13`}>
          Сравнение с прошлым годом и прогноз появятся, когда данных станет больше. Система не изображает сезонность по короткой истории.
        </Notice>
      )}

      <div className="grid gap-5 xl:grid-cols-[minmax(0,360px)_minmax(0,1fr)]">
        <Card padded={false} as="div">
          <ul aria-label="Показатели" className="flex flex-col p-2">
            {moduleKeys.map((r) => {
              const ind = idx.get(r.key, period);
              const sel = r.key === selectedKey;
              const change = changeOf(ind, r.unit);
              const series = idx.series(r.key, windowTo(idx.periods, period, 12)).filter((v) => v !== null) as number[];
              return (
                <li key={r.key}>
                  <button
                    type="button"
                    disabled={!idx.has(r.key)}
                    aria-pressed={sel}
                    title={r.formula_ru}
                    onClick={() => set({ key: r.key })}
                    className={cn(
                      'flex w-full items-center gap-3 rounded-[var(--radius-md)] px-3 py-2.5 text-left transition-colors',
                      sel ? 'bg-cyan-soft shadow-[inset_0_0_0_1px_rgba(6,182,212,0.35)]' : 'hover:bg-white/[0.04]',
                      !idx.has(r.key) && 'cursor-default hover:bg-transparent',
                    )}
                  >
                    <span className="min-w-0 flex-1">
                      <span className={cn('block text-[13px] font-medium', sel ? 'text-cyan-bright' : 'text-ink')}>{r.name_ru}</span>
                      {ind ? (
                        <span className="mt-0.5 flex flex-wrap items-center gap-2">
                          <span className="tnum text-[15px] font-semibold text-ink">{formatValue(ind.value, r.unit, currency)}</span>
                          {ind.prev_value !== null && <DeltaBadge text={deltaText(ind, r.unit, currency)} direction={directionOf(change)} trend={incomplete ? 'neutral' : trendOf(r, change)} />}
                        </span>
                      ) : (
                        <span className="mt-1 block">
                          <InsufficientData />
                          <span className="mt-0.5 block text-caption text-ink-3">{idx.has(r.key) ? `за ${formatPeriod(period)} нет значения` : missingReason(r.key, r.module, coverage.data)}</span>
                        </span>
                      )}
                    </span>
                    {series.length > 1 && <Sparkline values={series} width={72} height={28} />}
                  </button>
                </li>
              );
            })}
          </ul>
        </Card>

        {selectedKey ? (
          <IndicatorDetail idx={idx} reg={registry.data} k={selectedKey as IndicatorKey} period={period} range={range} setRange={setRange} currency={currency} anomalies={anomalies.data ?? []} />
        ) : (
          <Card><EmptyState title="В этом направлении пока нет показателей" message={`Чтобы они появились, ${missingReason('', module, coverage.data)}.`} /></Card>
        )}
      </div>

      <section id="anomalies" className="mt-5 scroll-mt-20">
        <Card
          title="Отклонения"
          subtitle="Выход показателя за ожидаемый диапазон. Тревоги — в худшую сторону; «лучше ожидаемого» — в хорошую; без оценки — у показателей без хорошего направления."
          actions={
            <div className="-mx-1 max-w-full overflow-x-auto px-1">
              <div className="min-w-max">
                <Segmented
                  label="Группа отклонений"
                  value={kind}
                  onChange={setKind}
                  options={[
                    { value: 'alarm', label: `Тревоги · ${groups.alarm.length}` },
                    { value: 'better', label: `Лучше ожидаемого · ${groups.better.length}` },
                    { value: 'neutral', label: `Без оценки · ${groups.neutral.length}` },
                  ]}
                />
              </div>
            </div>
          }
        >
          {anomalies.isPending ? (
            <Skeleton className="h-24" />
          ) : anomalies.isError ? (
            <ErrorState message={anomalies.error.message} onRetry={() => anomalies.refetch()} className="py-4" />
          ) : filtered.length === 0 ? (
            <EmptyState title="Отклонений нет" message={kind === 'alarm' ? 'Тревог нет: показатели не ушли за диапазон в худшую сторону.' : 'В этой группе отклонений нет.'} className="py-6" />
          ) : (
            <AnomalyList items={filtered} currency={currency} registry={registry.data} />
          )}
        </Card>
      </section>
    </>
  );
}

function IndicatorDetail({
  idx,
  reg,
  k,
  period,
  range,
  setRange,
  currency,
  anomalies,
}: {
  idx: IndicatorIndex;
  reg: Registry;
  k: IndicatorKey;
  period: string;
  range: '12' | '24';
  setRange: (r: '12' | '24') => void;
  currency: Currency;
  anomalies: Anomaly[];
}) {
  const item = reg.get(k)!;
  const forecast = useForecast(k);
  const ind = idx.get(k, period);
  const isLatest = period === idx.latestComplete;
  const periods = windowTo(idx.periods, period, Number(range));
  const points: TrendPoint[] = periods.map((p) => {
    const i = idx.get(k, p);
    return { period: p, value: i?.value ?? null, compare: i?.yoy_value ?? null };
  });
  const f = forecast.data;
  if (isLatest && f && f.base_period === period) {
    points[points.length - 1] = { ...points[points.length - 1], forecast: points[points.length - 1].value };
    for (const pt of f.points) points.push({ period: pt.period, forecast: pt.value, band: [pt.low, pt.high] });
  }
  const anomaly = anomalies.find((a) => a.indicator_key === k && a.period === period);
  const fmt = (v: number | null | undefined) => formatValue(v, item.unit, currency, false);
  const incomplete = idx.isIncomplete(period);
  const module = MODULES.find((m) => m.id === item.module)!;

  return (
    <Card
      title={item.name_ru}
      subtitle={`${formatPeriod(period)} · ${module.label.toLowerCase()}${item.better === null ? ' · без «хорошего» направления' : item.better === 'up' ? ' · лучше, когда растёт' : ' · лучше, когда снижается'}`}
      actions={<Segmented label="Глубина" value={range} onChange={setRange} options={[{ value: '12', label: '12 мес.' }, { value: '24', label: '24 мес.' }]} />}
    >
      <details className="mb-4 rounded-[var(--radius-md)] border border-line bg-white/[0.02] px-3 py-2 text-body text-ink-2">
        <summary className="flex cursor-pointer items-center gap-1.5 font-medium text-ink">
          <Sigma className="size-4 text-cyan-bright" aria-hidden /> Как считается
        </summary>
        <p className="mt-1.5">{item.formula_ru}</p>
      </details>
      <TrendChart
        title={`${item.name_ru}: динамика`}
        points={points}
        format={(v) => fmt(v)}
        formatAxis={(v) => (item.unit === 'money' ? formatMoneyShort(v, currency, { symbol: false }) : formatValue(v, item.unit, currency))}
        formatPeriod={(p) => `${formatPeriod(p, 'short')}${idx.isIncomplete(p) ? '*' : ''}`}
        labels={{ value: 'Факт', compare: 'Год назад', forecast: 'Прогноз' }}
        highlight={anomaly ? { period, low: anomaly.expected_low, high: anomaly.expected_high } : null}
      />
      {periods.some((p) => idx.isIncomplete(p)) && <p className="mt-2 text-caption text-ink-3">* месяц неполный</p>}
      {isLatest && f && (
        <p className="mt-2 text-caption text-ink-3">
          Прогноз: {methodLabel(f.method)}; коридор {formatPct(f.interval_level * 100, { digits: 0 })}
          {f.backtest ? `; средняя ошибка на истории ${formatValue(f.backtest.mae, item.unit, currency)} (у «как в прошлом месяце» — ${formatValue(f.backtest.mae_naive, item.unit, currency)})` : ''}.
        </p>
      )}
      {isLatest && f === null && <p className="mt-2 text-caption text-ink-3">Прогноз для этого показателя не строится: недостаточно истории.</p>}

      <h3 className="mt-6 mb-2 flex flex-wrap items-center gap-2 text-h3 font-semibold text-ink">
        Сравнение периодов
        {incomplete && (
          <span className="inline-flex items-center gap-1 rounded-full border border-info/30 bg-info-soft px-2 py-0.5 text-caption font-medium text-info">
            <CalendarClock className="size-3" aria-hidden /> месяц неполный
          </span>
        )}
      </h3>
      {ind ? (
        <ul className="flex flex-col">
          <CompareRow label={formatPeriod(period)} value={<span className="font-semibold">{fmt(ind.value)}</span>} />
          <CompareRow
            label="Предыдущий месяц"
            value={ind.prev_value == null ? <InsufficientData /> : fmt(ind.prev_value)}
            delta={
              ind.prev_value != null && (
                <DeltaBadge
                  text={deltaText(ind, item.unit, currency)}
                  direction={directionOf(changeOf(ind, item.unit))}
                  trend={incomplete ? 'neutral' : trendOf(item, changeOf(ind, item.unit))}
                />
              )
            }
          />
          <CompareRow
            label="Тот же месяц год назад"
            value={ind.yoy_value == null ? <InsufficientData /> : fmt(ind.yoy_value)}
            delta={
              ind.yoy_value != null && (
                <DeltaBadge
                  text={item.unit === 'pct' ? formatPp(ind.value - ind.yoy_value) : formatDelta(ind.yoy_change_pct, null, item.unit)}
                  direction={directionOf(item.unit === 'pct' ? ind.value - ind.yoy_value : ind.yoy_change_pct)}
                  trend={trendOf(item, item.unit === 'pct' ? ind.value - ind.yoy_value : ind.yoy_change_pct)}
                />
              )
            }
          />
        </ul>
      ) : (
        <InsufficientData what={'за ' + formatPeriod(period)} />
      )}
      {anomaly && (
        <Notice tone={anomalyKind(anomaly, reg) === 'better' ? 'success' : anomalyKind(anomaly, reg) === 'neutral' ? 'info' : anomaly.severity === 'high' ? 'danger' : 'warning'} className="mt-4" title={anomalyKind(anomaly, reg) === 'better' ? 'В этом периоде — лучше ожидаемого' : 'В этом периоде отклонение'}>
          Ожидалось {fmt(anomaly.expected_low)} — {fmt(anomaly.expected_high)}, факт {fmt(anomaly.actual)}.
        </Notice>
      )}
    </Card>
  );
}

function CompareRow({ label, value, delta }: { label: string; value: React.ReactNode; delta?: React.ReactNode }) {
  return (
    <li className="tnum flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-line py-2.5 text-body first:border-t-0">
      <span className="text-ink-2">{label}</span>
      <span className="flex flex-wrap items-center justify-end gap-2 text-ink">
        {value}
        {delta}
      </span>
    </li>
  );
}
