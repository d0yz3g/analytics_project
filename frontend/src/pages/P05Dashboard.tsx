/**
 * P05. Главная (Ч2): ключевые финансовые показатели, динамика, отклонения (тревоги отдельно от
 * «лучше ожидаемого», R20), быстрый запуск диагностики, колесо баланса, прогноз, последняя загрузка.
 * Данные: GET /data/coverage, /indicators/registry, /indicators, /anomalies, /forecast, /uploads, /wheel/snapshots/latest.
 * Если данных нет — не подставляем нули, а объясняем и предлагаем загрузку.
 */
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, ArrowRight, Banknote, CalendarClock, CloudUpload, Coins, Percent, Receipt, Sparkles, Stethoscope, Target, TrendingUp } from 'lucide-react';
import { useMemo, useState, type ReactNode } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api } from '../api';
import { qk, useAnomalies, useCoverage, useCurrency, useForecast, useIndicators, useRegistry, useSession, useUploads } from '../app/queries';
import type { Currency, IndicatorKey } from '../contracts/generated';
import { BLOCKS, PROBLEMS, methodLabel } from '../contracts/labels';
import {
  Badge,
  Button,
  Card,
  DeltaBadge,
  EmptyState,
  ErrorState,
  KpiCard,
  Notice,
  PageHeader,
  RadarWheel,
  Segmented,
  Select,
  Skeleton,
  TrendChart,
  type TrendPoint,
} from '../design-system';
import { formatDateTime, formatInt, formatMoneyShort, formatPct, formatPeriod, formatPeriodGenitive, formatValue } from '../lib/format';
import { IndicatorIndex, changeOf, deltaText, directionOf, trendOf, windowTo, type Registry } from '../lib/indicators';
import { AnomalyList, splitAnomalies } from './AnomalyList';

export function P05Dashboard() {
  const coverage = useCoverage();
  const company = useSession().data?.company;
  const location = useLocation();
  const fromImport = (location.state as { fromImport?: string } | null)?.fromImport;

  if (coverage.isPending) return <DashboardSkeleton />;
  if (coverage.isError) return <Card><ErrorState message={coverage.error.message} onRetry={() => coverage.refetch()} /></Card>;

  const empty = !coverage.data.sales && !coverage.data.money;
  return (
    <>
      <PageHeader
        title="Главная"
        subtitle={company ? `${company.name} · ${company.industry}` : undefined}
        actions={
          <Link to="/import">
            <Button size="sm" icon={<CloudUpload className="size-4" />}>Загрузить данные</Button>
          </Link>
        }
      />
      {fromImport && <Notice tone="success" className="mb-5" title="Данные загружены, показатели пересчитаны" />}
      {empty ? <NoData /> : <DashboardBody hasMoney={!!coverage.data.money} hasSales={!!coverage.data.sales} hasBalance={coverage.data.has_opening_balance} />}
    </>
  );
}

function NoData() {
  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,380px)]">
      <Card>
        <EmptyState
          icon={CloudUpload}
          title="Пока нет данных для показателей"
          message="Загрузите продажи и движение денег из Excel или CSV. После загрузки появятся показатели, динамика, отклонения и полное колесо баланса."
          action={<Link to="/import"><Button icon={<CloudUpload className="size-4" />}>Загрузить данные</Button></Link>}
        />
      </Card>
      <WheelSummary />
    </div>
  );
}

function DashboardBody({ hasMoney, hasSales, hasBalance }: { hasMoney: boolean; hasSales: boolean; hasBalance: boolean }) {
  const currency = useCurrency();
  const indicators = useIndicators();
  const registry = useRegistry();
  const anomalies = useAnomalies();
  const navigate = useNavigate();
  const idx = useMemo(() => new IndicatorIndex(indicators.data ?? []), [indicators.data]);
  const [period, setPeriod] = useState<string | null>(null);
  const current = period ?? idx.latestComplete;

  if (indicators.isPending || registry.isPending) return <DashboardSkeleton />;
  if (indicators.isError) return <Card><ErrorState message={indicators.error.message} onRetry={() => indicators.refetch()} /></Card>;
  if (registry.isError) return <Card><ErrorState message={registry.error.message} onRetry={() => registry.refetch()} /></Card>;
  if (!current) return <Card><EmptyState title="Нет рассчитанных показателей" message="Данные загружены, но показатели ещё не рассчитаны. Обновите страницу через минуту." /></Card>;

  const reg = registry.data;
  const incomplete = idx.isIncomplete(current);
  const last12 = windowTo(idx.periods, current, 12);
  const kpi = (key: IndicatorKey, icon: ReactNode, sub?: (p: string) => string | null, missing?: string) => {
    const item = reg.get(key);
    const unit = item?.unit ?? 'money';
    const ind = idx.get(key, current);
    const change = changeOf(ind, unit);
    return (
      <KpiCard
        key={key}
        label={item?.name_ru ?? key}
        hint={item?.formula_ru}
        icon={icon}
        value={ind ? formatValue(ind.value, unit, currency) : null}
        missing={missing}
        delta={
          ind &&
          (ind.prev_value === null ? (
            <span className="text-caption text-ink-3">Нет прошлого месяца для сравнения</span>
          ) : (
            <DeltaBadge text={`${deltaText(ind, unit, currency)} к пред. мес.`} direction={directionOf(change)} trend={incomplete ? 'neutral' : trendOf(item, change)} />
          ))
        }
        sub={ind ? sub?.(current) ?? (ind.yoy_change_pct != null ? `Год к году: ${formatPct(ind.yoy_change_pct, { sign: true })}` : undefined) : undefined}
        spark={ind ? (idx.series(key, last12).filter((v) => v !== null) as number[]) : undefined}
        onClick={ind ? () => navigate(`/monitoring?key=${key}&period=${current}`) : undefined}
      />
    );
  };
  const needMoney = 'Загрузите движение денег';
  const groups = splitAnomalies(anomalies.data ?? [], reg);

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-body text-ink-2">
          Период
          <Select value={current} onChange={(e) => setPeriod(e.target.value)} className="h-9 w-auto min-w-44" aria-label="Отчётный период">
            {[...idx.periods].reverse().map((p) => (
              <option key={p} value={p}>
                {formatPeriod(p)}
                {idx.isIncomplete(p) ? ' (неполный)' : ''}
              </option>
            ))}
          </Select>
        </label>
        <div className="flex flex-wrap gap-2">
          {incomplete && <IncompleteBadge />}
          {(!hasMoney || !hasSales) && (
            <Badge tone="warning" icon={<AlertTriangle className="size-3" />}>
              Частичные данные: {hasSales ? 'нет движения денег' : 'нет продаж'}
            </Badge>
          )}
        </div>
      </div>
      {incomplete && (
        <Notice tone="info" title={`${formatPeriod(current)} — месяц неполный`}>
          Данные обрываются раньше конца месяца. Значения показаны, но сравнивать их с прошлым месяцем рано: динамика помечена серым.
        </Notice>
      )}

      <section aria-label="Ключевые показатели" className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-5">
        {kpi('revenue', <Coins className="size-4" />, undefined, 'Загрузите продажи')}
        {kpi('opex', <Receipt className="size-4" />, (p) => {
          const c = idx.get('cogs', p);
          return c ? `Себестоимость: ${formatMoneyShort(c.value, currency)}` : null;
        }, needMoney)}
        {kpi('profit', <TrendingUp className="size-4" />, undefined, hasSales ? needMoney : 'Нужны продажи и движение денег')}
        {kpi('profit_margin_pct', <Percent className="size-4" />, undefined, hasSales ? needMoney : 'Нужны продажи и движение денег')}
        {kpi('net_cash_flow', <Banknote className="size-4" />, (p) => {
          const c = idx.get('cash_balance', p);
          return c ? `Остаток: ${formatMoneyShort(c.value, currency)}` : hasBalance ? null : 'Остаток: задайте начальный остаток';
        }, needMoney)}
      </section>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,380px)]">
        <DynamicsCard idx={idx} reg={reg} period={current} currency={currency} />
        <WheelSummary />
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,380px)]">
        <div className="flex min-w-0 flex-col gap-5">
          <Card
            title="Тревоги"
            subtitle="Показатель ушёл за ожидаемый диапазон в худшую сторону. Это сигнал проверить, а не готовая причина."
            actions={<Link to="/monitoring#anomalies" className="text-body font-medium text-ink-accent hover:underline">Все отклонения</Link>}
          >
            {anomalies.isPending ? (
              <Skeleton className="h-28" />
            ) : anomalies.isError ? (
              <ErrorState message={anomalies.error.message} onRetry={() => anomalies.refetch()} className="py-4" />
            ) : groups.alarm.length === 0 ? (
              <EmptyState title="Тревог нет" message="Показатели не ушли за ожидаемый диапазон в худшую сторону." className="py-6" />
            ) : (
              <AnomalyList items={groups.alarm} currency={currency} registry={reg} limit={3} />
            )}
          </Card>
          {groups.better.length + groups.neutral.length > 0 && (
            <Card icon={<Sparkles className="size-[18px]" />} title="Лучше ожидаемого и без оценки" subtitle="Отклонения в хорошую сторону и по показателям без «хорошего» направления — не тревога.">
              <AnomalyList items={[...groups.better, ...groups.neutral]} currency={currency} registry={reg} limit={3} />
            </Card>
          )}
        </div>
        <div className="flex flex-col gap-5">
          <QuickDiagnosis />
          <ForecastCard currency={currency} reg={reg} />
          <LastUpload />
        </div>
      </div>
    </div>
  );
}

function IncompleteBadge() {
  return (
    <Badge tone="info" icon={<CalendarClock className="size-3" />}>
      Месяц неполный
    </Badge>
  );
}

const DYNAMICS: { value: IndicatorKey; label: string }[] = [
  { value: 'revenue', label: 'Выручка' },
  { value: 'profit', label: 'Прибыль' },
  { value: 'net_cash_flow', label: 'Денежный поток' },
];

function DynamicsCard({ idx, reg, period, currency }: { idx: IndicatorIndex; reg: Registry; period: string; currency: Currency }) {
  const options = DYNAMICS.filter((d) => idx.has(d.value));
  const [key, setKey] = useState<IndicatorKey>(options[0]?.value ?? 'revenue');
  const forecast = useForecast(key);
  const periods = windowTo(idx.periods, period, 12);
  const isLatest = period === idx.latestComplete;
  const points: TrendPoint[] = periods.map((p) => {
    const i = idx.get(key, p);
    return { period: p, value: i?.value ?? null, compare: i?.yoy_value ?? null };
  });
  const f = forecast.data;
  if (isLatest && f && f.base_period === period) {
    points[points.length - 1] = { ...points[points.length - 1], forecast: points[points.length - 1].value };
    for (const pt of f.points) points.push({ period: pt.period, forecast: pt.value, band: [pt.low, pt.high] });
  }
  const item = reg.get(key);
  const unit = item?.unit ?? 'money';
  return (
    <Card
      title="Динамика"
      subtitle={`12 месяцев до ${formatPeriodGenitive(period)}; тот же месяц прошлого года${isLatest && f ? ' и прогноз' : ''}`}
      actions={options.length > 1 && <Segmented label="Показатель" value={key} onChange={setKey} options={options} />}
    >
      <TrendChart
        title={`${item?.name_ru ?? key} по месяцам`}
        points={points}
        format={(v) => formatValue(v, unit, currency, false)}
        formatAxis={(v) => formatMoneyShort(v, currency, { symbol: false })}
        formatPeriod={(p) => `${formatPeriod(p, 'short')}${idx.isIncomplete(p) ? '*' : ''}`}
        labels={{ value: item?.name_ru ?? key, compare: 'Год назад', forecast: 'Прогноз' }}
      />
      {idx.periods.some((p) => periods.includes(p) && idx.isIncomplete(p)) && <p className="mt-2 text-caption text-ink-3">* месяц неполный</p>}
    </Card>
  );
}

function WheelSummary() {
  const wheel = useQuery({ queryKey: qk.wheel(undefined), queryFn: () => api.wheel.latest() });
  const s = wheel.data;
  return (
    <Card
      icon={<Target className="size-[18px]" />}
      title="Колесо баланса"
      subtitle={s ? (s.kind === 'full' ? `Полная оценка · ${formatPeriod(s.period)}` : 'Предварительная оценка по анкете') : undefined}
      actions={s && <Badge tone={s.kind === 'full' ? 'accent' : 'warning'}>{s.kind === 'full' ? 'Полное' : 'Предварительное'}</Badge>}
    >
      {wheel.isPending ? (
        <Skeleton className="aspect-square w-full" />
      ) : wheel.isError ? (
        <ErrorState message={wheel.error.message} onRetry={() => wheel.refetch()} className="py-4" />
      ) : (
        <>
          <RadarWheel axes={s!.axes.map((a) => ({ id: a.block, label: BLOCKS.find((b) => b.id === a.block)!.short, score: a.score, flag: !!a.mismatch }))} />
          <Link to="/wheel" className="mt-3 flex items-center justify-center gap-1.5 rounded-[var(--radius-md)] border border-line-accent bg-cyan-soft py-2.5 text-body font-semibold text-cyan-bright hover:brightness-110">
            Подробнее и ТРИЗ-гипотезы <ArrowRight className="size-4" />
          </Link>
        </>
      )}
    </Card>
  );
}

function QuickDiagnosis() {
  return (
    <Card icon={<Stethoscope className="size-[18px]" />} title="Быстрый запуск диагностики">
      <div className="grid grid-cols-2 gap-2">
        {PROBLEMS.map((p) => (
          <Link
            key={p.id}
            to={`/diagnosis?type=${p.id}`}
            className="rounded-[var(--radius-md)] border border-line bg-white/[0.03] p-3 transition-colors hover:border-line-accent hover:bg-cyan-soft"
          >
            <span className="block text-[13px] font-semibold text-ink">{p.title}</span>
            <span className="mt-0.5 block text-caption text-ink-3">{p.question.split(' — ')[0]}</span>
          </Link>
        ))}
      </div>
    </Card>
  );
}

function ForecastCard({ currency, reg }: { currency: Currency; reg: Registry }) {
  const f = useForecast('revenue');
  const unit = reg.get('revenue')?.unit ?? 'money';
  return (
    <Card title="Прогноз выручки" subtitle={f.data ? `На ${f.data.points.length} мес. после ${formatPeriodGenitive(f.data.base_period)}, коридор ${formatPct(f.data.interval_level * 100, { digits: 0 })}` : 'На ближайшие месяцы, с коридором'}>
      {f.isPending ? (
        <Skeleton className="h-20" />
      ) : f.isError ? (
        <ErrorState message={f.error.message} onRetry={() => f.refetch()} className="py-4" />
      ) : !f.data ? (
        <p className="text-body text-ink-3">Недостаточно истории для прогноза: нужно не меньше 6 полных месяцев продаж.</p>
      ) : (
        <>
          <ul className="flex flex-col gap-2">
            {f.data.points.map((p) => (
              <li key={p.period} className="flex items-baseline justify-between gap-3">
                <span className="text-body text-ink-2">{formatPeriod(p.period)}</span>
                <span className="tnum text-right">
                  <span className="font-semibold text-ink">{formatValue(p.value, unit, currency)}</span>
                  <span className="block text-caption text-ink-3">{formatValue(p.low, unit, currency)} — {formatValue(p.high, unit, currency)}</span>
                </span>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-caption text-ink-3">
            Метод: {methodLabel(f.data.method)}, история {formatInt(f.data.history_months)} мес.
            {f.data.backtest && (f.data.beats_naive ? ' На истории точнее простого «как в прошлом месяце».' : ' На истории не точнее простого «как в прошлом месяце» — ориентир, не план.')}
          </p>
        </>
      )}
    </Card>
  );
}

function LastUpload() {
  const uploads = useUploads();
  const u = uploads.data?.[0];
  if (!u) return null;
  const failed = u.status === 'failed';
  return (
    <Link to="/uploads" className="glass flex items-center gap-3 rounded-[var(--radius-lg)] p-4 hover:border-line-accent">
      <span className={`grid size-10 shrink-0 place-items-center rounded-[10px] ${failed ? 'bg-danger-soft text-danger' : 'bg-positive-soft text-positive'}`} aria-hidden>
        <CloudUpload className="size-5" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-[13px] font-semibold text-ink">Последняя загрузка · {formatDateTime(u.created_at)}</span>
        <span className="block truncate text-caption text-ink-3">
          {u.kind === 'sales' ? 'Продажи' : u.kind === 'money' ? 'Движение денег' : 'Тип не определён'} ·{' '}
          {failed ? 'не загружена' : u.status === 'processing' ? 'обрабатывается' : `${formatInt(u.rows_loaded)} строк, отброшено ${formatInt(u.rows_dropped)}`}
        </span>
      </span>
      <ArrowRight className="size-4 text-ink-3" aria-hidden />
    </Link>
  );
}

function DashboardSkeleton() {
  return (
    <div className="flex flex-col gap-5" role="status" aria-label="Загрузка показателей">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-5">
        {[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-36" />)}
      </div>
      <Skeleton className="h-80" />
    </div>
  );
}
