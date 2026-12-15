/**
 * P09. Колесо баланса бизнеса (Ч2): P09.1 предварительное, P09.2 полное,
 * P09.3 история снимков и сравнение, P09.4 ТРИЗ-гипотезы внутри колеса.
 * API: GET /wheel/snapshots (WheelSnapshotSummary), /wheel/snapshots/{id}, /wheel/snapshots/{id}/triz.
 * Правила: всегда 9 осей; ось без оснований — «Недостаточно данных» и причина none_reason_ru, не ноль;
 * тренд оси — за 3 последних снимка; общего балла колеса нет (решение автора);
 * данные важнее анкеты, расхождение показывается; гипотеза — предположение, не причина.
 */
import { useQueries, useQuery } from '@tanstack/react-query';
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Bot,
  CloudUpload,
  FileText,
  FlaskConical,
  GitCompareArrows,
  Lightbulb,
  Scale,
} from 'lucide-react';
import { useMemo, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { api } from '../api';
import { qk } from '../app/queries';
import type { Axis, TrizHypothesis, WheelSnapshot, WheelSnapshotSummary } from '../contracts/generated';
import { BLOCKS, blockName } from '../contracts/labels';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorState,
  InsufficientData,
  Notice,
  PageHeader,
  RadarWheel,
  Segmented,
  Select,
  Skeleton,
  cn,
} from '../design-system';
import { formatDateTime, formatNumber, formatPeriod, formatScore } from '../lib/format';

type WheelAxis = Axis;

const SOURCE: Record<WheelAxis['source'], { label: string; tone: 'accent' | 'info' | 'neutral' | 'warning' }> = {
  data: { label: 'По данным', tone: 'accent' },
  profile: { label: 'По анкете', tone: 'info' },
  both: { label: 'Данные и анкета', tone: 'accent' },
  none: { label: 'Нет оснований', tone: 'neutral' },
};

function snapshotLabel(s: WheelSnapshotSummary) {
  return s.kind === 'preliminary' ? 'Предварительное (по анкете)' : `${formatPeriod(s.period)} · полное`;
}

export function P09Wheel() {
  const list = useQuery({ queryKey: qk.wheelList, queryFn: () => api.wheel.list() });
  const [selected, setSelected] = useState<string | undefined>(undefined);
  const snapId = selected ?? list.data?.[0]?.snapshot_id;
  const wheel = useQuery({ queryKey: qk.wheel(snapId), queryFn: () => api.wheel.get(snapId!), enabled: !!snapId });
  const triz = useQuery({ queryKey: qk.triz(snapId ?? ''), queryFn: () => api.wheel.triz(snapId!), enabled: !!snapId && wheel.data?.kind === 'full' });
  const location = useLocation();
  const fromOnboarding = (location.state as { fromOnboarding?: boolean } | null)?.fromOnboarding;
  const [axisSel, setAxisSel] = useState<string | null>(null);
  const [compare, setCompare] = useState<'none' | 'profile' | 'previous'>('none');

  const info = list.data?.find((s) => s.snapshot_id === snapId);
  const fullList = (list.data ?? []).filter((s) => s.kind === 'full');
  const prevInfo = info?.kind === 'full' ? fullList[fullList.findIndex((s) => s.snapshot_id === snapId) + 1] : undefined;
  const prevWheel = useQuery({ queryKey: qk.wheel(prevInfo?.snapshot_id), queryFn: () => api.wheel.get(prevInfo!.snapshot_id), enabled: compare === 'previous' && !!prevInfo });
  // Тренд оси — по трём последним полным снимкам до выбранного включительно.
  const trendIds = info?.kind === 'full' ? fullList.slice(fullList.findIndex((s) => s.snapshot_id === snapId), fullList.findIndex((s) => s.snapshot_id === snapId) + 3).map((s) => s.snapshot_id) : [];
  const trendSnaps = useQueries({ queries: trendIds.map((id) => ({ queryKey: qk.wheel(id), queryFn: () => api.wheel.get(id) })) });
  const trendData = trendSnaps.every((q) => q.data) ? (trendSnaps.map((q) => q.data!).reverse() as WheelSnapshot[]) : [];

  if (list.isPending || (snapId && wheel.isPending)) return <><PageHeader title="Колесо баланса" /><Skeleton className="h-[520px]" /></>;
  if (list.isError) return <Card><ErrorState message={list.error.message} onRetry={() => list.refetch()} /></Card>;
  if (wheel.isError) return <Card><ErrorState message={wheel.error.message} onRetry={() => wheel.refetch()} /></Card>;
  if (!wheel.data || !info) return <Card><EmptyState title="Колесо ещё не построено" message="Оно появится после заполнения анкеты." /></Card>;

  const snapshot = wheel.data;
  const isPrelim = snapshot.kind === 'preliminary';
  const axes = snapshot.axes;
  const scored = axes.filter((a) => a.score != null);
  const strong = scored.filter((a) => (a.score as number) >= 7).length;
  const risk = scored.filter((a) => (a.score as number) < 4).length;
  const none = axes.length - scored.length;
  const mismatches = axes.filter((a) => a.mismatch).length;

  const compareOf = (a: WheelAxis) => {
    if (compare === 'profile') return a.profile_score;
    if (compare === 'previous') return prevWheel.data?.axes.find((x) => x.block === a.block)?.score ?? null;
    return null;
  };

  return (
    <>
      <PageHeader
        title="Колесо баланса"
        subtitle="Оценка девяти блоков бизнес-модели по шкале 0–10, где 0 — критический риск. Баллы считает система по данным; анкета добавляет признаки."
        eyebrow={<Badge tone={isPrelim ? 'warning' : 'accent'}>{isPrelim ? 'Предварительная оценка' : `Полная оценка · ${formatPeriod(snapshot.period)}`}</Badge>}
        actions={
          <label className="flex items-center gap-2 text-body text-ink-2">
            <span className="sr-only sm:not-sr-only">Снимок</span>
            <Select value={snapId} onChange={(e) => { setSelected(e.target.value); setAxisSel(null); setCompare('none'); }} className="h-9 w-auto min-w-56" aria-label="Снимок колеса">
              {list.data.map((s) => <option key={s.snapshot_id} value={s.snapshot_id}>{snapshotLabel(s)}</option>)}
            </Select>
          </label>
        }
      />

      {isPrelim && (
        <Notice
          tone={fromOnboarding ? 'success' : 'info'}
          className="mb-5"
          title={fromOnboarding ? 'Профиль сохранён. Это предварительное колесо — этап 4 из 5' : 'Предварительная оценка по анкете'}
          action={<Link to="/import"><Button size="sm" icon={<CloudUpload className="size-4" />}>Загрузить данные</Button></Link>}
        >
          Полноценный анализ требует загрузки данных: тогда баллы посчитаются по продажам и движению денег, а расхождения с анкетой будут видны.
        </Notice>
      )}

      <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Сильные оси (7+)" value={String(strong)} tone="positive" />
        <Stat label="Зона риска (<4)" value={String(risk)} tone={risk ? 'danger' : undefined} />
        <Stat label="Недостаточно данных" value={String(none)} tone={none ? 'neutral' : undefined} />
        <Stat label="Расхождения с анкетой" value={String(mismatches)} tone={mismatches ? 'warning' : 'neutral'} />
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
        <Card
          title="Девять блоков"
          subtitle={isPrelim ? 'Источник: анкета. Ось «Ключевые виды деятельности» оценивается только по данным.' : 'Нажмите на ось, чтобы открыть подробности'}
          actions={
            !isPrelim && (
              <Segmented
                label="Сравнить с"
                value={compare}
                onChange={setCompare}
                options={[
                  { value: 'none', label: 'Без сравнения' },
                  { value: 'profile', label: 'Анкета' },
                  ...(prevInfo ? [{ value: 'previous' as const, label: 'Прошлый месяц' }] : []),
                ]}
              />
            )
          }
        >
          <RadarWheel
            axes={axes.map((a) => ({ id: a.block, label: BLOCKS.find((b) => b.id === a.block)!.short, score: a.score, compare: compareOf(a), flag: !!a.mismatch }))}
            selected={axisSel}
            onSelect={(id) => {
              setAxisSel(id);
              document.getElementById(`axis-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
            }}
            mainLabel={isPrelim ? 'Оценка по анкете' : 'Итоговая оценка'}
            compareLabel={compare === 'profile' ? 'Анкета' : compare === 'previous' ? `Снимок ${formatPeriod(prevInfo?.period)}` : undefined}
          />
          <p className="mt-3 text-center text-caption text-ink-3">Снимок от {formatDateTime(snapshot.created_at)} · версия профиля {snapshot.profile_version}</p>
        </Card>

        <section aria-label="Подробности по осям" className="flex flex-col gap-2.5 xl:max-h-[760px] xl:overflow-y-auto xl:pr-1">
          {axes.map((a) => (
            <AxisCard key={a.block} a={a} selected={axisSel === a.block} onSelect={() => setAxisSel(a.block)} trend={trendData.length >= 2 ? trendData.map((t) => ({ period: t.period!, score: t.axes.find((x) => x.block === a.block)?.score ?? null })) : null} />
          ))}
        </section>
      </div>

      <TrizSection triz={triz.data ?? []} loading={triz.isPending && !isPrelim} error={triz.error?.message ?? null} isPrelim={isPrelim} />
      <HistorySection list={list.data} />

      <div className="mt-6 flex flex-col gap-2 sm:flex-row sm:justify-between">
        <Link to="/dashboard"><Button variant="secondary">На главную</Button></Link>
        <Link to="/diagnosis"><Button iconRight={<ArrowRight className="size-4" />}>Запустить диагностику</Button></Link>
      </div>
    </>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: 'positive' | 'danger' | 'neutral' | 'warning' }) {
  return (
    <div className="glass rounded-[var(--radius-lg)] p-4">
      <p className="label-caps">{label}</p>
      <p className={cn('tnum mt-1 text-[24px] font-bold', tone === 'positive' ? 'text-positive' : tone === 'danger' ? 'text-danger' : tone === 'warning' ? 'text-warning' : tone === 'neutral' ? 'text-ink-2' : 'text-cyan-bright')}>{value}</p>
    </div>
  );
}

function scoreTone(s: number) {
  return s >= 7 ? 'text-positive' : s < 4 ? 'text-danger' : 'text-warning';
}

function AxisCard({ a, selected, onSelect, trend }: { a: WheelAxis; selected: boolean; onSelect: () => void; trend: { period: string; score: number | null }[] | null }) {
  const src = SOURCE[a.source];
  const scored = trend?.filter((t) => t.score !== null) ?? [];
  const delta = scored.length >= 2 ? scored[scored.length - 1].score! - scored[0].score! : null;
  return (
    <article
      id={`axis-${a.block}`}
      onClick={onSelect}
      className={cn('glass scroll-mt-20 rounded-[var(--radius-lg)] p-4 transition-colors', selected && 'border-cyan shadow-[var(--shadow-glow)]')}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-h3 font-semibold text-ink">{blockName(a.block)}</h3>
          <div className="mt-1 flex flex-wrap gap-1.5">
            <Badge tone={src.tone}>{src.label}</Badge>
            {a.source === 'both' && (
              <span className="tnum text-caption text-ink-3">данные {formatScore(a.data_score)} · анкета {formatScore(a.profile_score)}</span>
            )}
          </div>
        </div>
        {a.score == null ? <InsufficientData /> : <span className={cn('tnum text-[24px] font-bold', scoreTone(a.score))}>{formatScore(a.score)}</span>}
      </div>
      {a.source === 'none' && a.none_reason_ru && <p className="mt-2 text-body text-ink-2">{a.none_reason_ru}</p>}
      {trend && (
        <p className="tnum mt-2 flex flex-wrap items-center gap-x-1.5 text-caption text-ink-3" aria-label="Тренд оси за последние снимки">
          <span>Тренд:</span>
          {trend.map((t, i) => (
            <span key={t.period} className="whitespace-nowrap">
              {i > 0 && <span aria-hidden>→ </span>}
              <span className="text-ink-2">{formatPeriod(t.period, 'short')}</span> {t.score === null ? 'нет данных' : formatScore(t.score)}
            </span>
          ))}
          {delta !== null && delta !== 0 && (
            <span className={cn('font-semibold', delta > 0 ? 'text-positive' : 'text-danger')}>({formatNumber(delta, 1, { sign: true })})</span>
          )}
        </p>
      )}
      {a.drivers.length > 0 && (
        <ul className="mt-2.5 flex flex-col gap-1">
          {a.drivers.map((d) => (
            <li key={d.code} className="flex items-start gap-1.5 text-body text-ink-2">
              {d.effect === 'up' ? <ArrowUpRight className="mt-0.5 size-3.5 shrink-0 text-positive" aria-label="повышает" /> : <ArrowDownRight className="mt-0.5 size-3.5 shrink-0 text-danger" aria-label="понижает" />}
              <span className="min-w-0 flex-1">{d.text_ru}</span>
              {/* Ч17: у драйвера из данных заполнены metric и value (значение уже в тексте), у драйвера анкеты — нет. */}
              <span className="shrink-0 text-caption text-ink-3" title={d.metric ? `Метрика драйвера: ${d.metric}` : undefined}>{d.metric ? 'данные' : 'анкета'}</span>
            </li>
          ))}
        </ul>
      )}
      {a.mismatch && (
        <div className="mt-3 rounded-[var(--radius-md)] border border-warning/30 bg-warning-soft p-3 text-body">
          <p className="flex items-center gap-1.5 font-semibold text-warning"><Scale className="size-4" aria-hidden /> Анкета и данные расходятся</p>
          <dl className="mt-1.5 grid gap-1.5 sm:grid-cols-2">
            <div><dt className="text-caption text-ink-3">В анкете</dt><dd className="text-ink-2">{a.mismatch.profile_says}</dd></div>
            <div><dt className="text-caption text-ink-3">По данным</dt><dd className="text-ink">{a.mismatch.data_says}</dd></div>
          </dl>
          <p className="mt-1.5 text-caption text-ink-3">Оценка опирается на данные. Если анкета устарела — обновите её в профиле.</p>
        </div>
      )}
    </article>
  );
}

function TrizSection({ triz, isPrelim, loading, error }: { triz: TrizHypothesis[]; isPrelim: boolean; loading: boolean; error: string | null }) {
  return (
    <section className="mt-5" aria-labelledby="triz-title">
      <Card
        icon={<Lightbulb className="size-[18px]" />}
        title={<span id="triz-title">ТРИЗ-гипотезы</span>}
        subtitle="Противоречия между осями и приёмы ТРИЗ, которые могут помочь"
      >
        <Notice tone="info" className="mb-4" title="Это предположения, а не установленные причины">
          Пары осей и приёмы выбирает система по правилам; текст формулирует языковая модель. Каждую гипотезу нужно проверить.
        </Notice>
        {isPrelim ? (
          <EmptyState icon={FlaskConical} title="Гипотезы появятся после загрузки данных" message="Противоречия ищутся по оценкам из данных: предварительного колеса для этого недостаточно." className="py-6" />
        ) : loading ? (
          <Skeleton className="h-40" />
        ) : error ? (
          <ErrorState message={error} className="py-4" />
        ) : triz.length === 0 ? (
          <EmptyState icon={FlaskConical} title="Противоречий не найдено" message="Типовые пары осей не показывают конфликта в этом периоде." className="py-6" />
        ) : (
          <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-3">
            {triz.map((t, i) => (
              <article key={t.id} className="flex flex-col rounded-[var(--radius-lg)] border border-line bg-white/[0.03] p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="label-caps text-warning">Противоречие {i + 1}</span>
                  <Badge tone={t.confidence === 'medium' ? 'warning' : 'neutral'}>Уверенность: {t.confidence === 'medium' ? 'средняя' : 'низкая'}</Badge>
                </div>
                <h3 className="mt-1.5 flex flex-wrap items-center gap-1.5 text-h3 font-semibold text-ink">
                  {blockName(t.axes[0])} <GitCompareArrows className="size-4 text-ink-3" aria-label="против" /> {blockName(t.axes[1])}
                </h3>
                <p className="mt-2 text-body text-ink-2">{t.contradiction_ru}</p>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {t.principles.map((p) => <Badge key={p.number} tone="info">Приём {p.number}: {p.name_ru}</Badge>)}
                </div>
                <p className="mt-3 text-caption font-semibold text-ink-3">Идея</p>
                <p className="text-body text-ink">{t.idea_ru}</p>
                <p className="mt-2 text-caption font-semibold text-ink-3">Что проверить</p>
                <p className="text-body text-ink-accent">{t.check_ru}</p>
                <p className="mt-auto flex items-center gap-1.5 pt-3 text-caption text-ink-3">
                  {t.llm_used_fallback ? <FileText className="size-3.5" aria-hidden /> : <Bot className="size-3.5" aria-hidden />}
                  {t.llm_used_fallback ? 'Шаблонный текст' : 'Подготовлено ИИ'}
                </p>
              </article>
            ))}
          </div>
        )}
      </Card>
    </section>
  );
}

/** P09.3: история снимков и сравнение двух снимков по осям. */
function HistorySection({ list }: { list: WheelSnapshotSummary[] }) {
  const [a, setA] = useState(list[0]?.snapshot_id);
  const [b, setB] = useState(list[1]?.snapshot_id);
  const wa = useQuery({ queryKey: qk.wheel(a), queryFn: () => api.wheel.get(a!), enabled: !!a });
  const wb = useQuery({ queryKey: qk.wheel(b), queryFn: () => api.wheel.get(b!), enabled: !!b });
  const rows = useMemo(
    () => BLOCKS.map((bl) => ({ bl, x: wa.data?.axes.find((x) => x.block === bl.id)?.score ?? null, y: wb.data?.axes.find((x) => x.block === bl.id)?.score ?? null })),
    [wa.data, wb.data],
  );
  const name = (id?: string) => {
    const s = list.find((x) => x.snapshot_id === id);
    return s ? (s.kind === 'preliminary' ? 'Предварительное' : formatPeriod(s.period, 'short')) : '—';
  };

  return (
    <section className="mt-5">
      <Card title="История снимков" subtitle="Снимок сохраняется за каждый период. Сравните два снимка по осям.">
        <ol className="mb-4 flex gap-2 overflow-x-auto pb-1">
          {list.map((s) => (
            <li key={s.snapshot_id} className="min-w-36 shrink-0 rounded-[var(--radius-md)] border border-line bg-white/[0.03] p-3">
              <p className="text-[13px] font-semibold text-ink">{s.kind === 'preliminary' ? 'Предварительное' : formatPeriod(s.period)}</p>
              <p className="text-caption text-ink-3">{s.kind === 'preliminary' ? 'по анкете' : 'по данным и анкете'}</p>
            </li>
          ))}
        </ol>
        {list.length < 2 ? (
          <p className="text-body text-ink-3">Для сравнения нужно хотя бы два снимка. Новый снимок появится после загрузки данных за следующий период.</p>
        ) : (
          <>
            <div className="mb-3 grid gap-3 sm:grid-cols-2">
              <Select aria-label="Первый снимок" value={a} onChange={(e) => setA(e.target.value)}>
                {list.map((s) => <option key={s.snapshot_id} value={s.snapshot_id}>{snapshotLabel(s)}</option>)}
              </Select>
              <Select aria-label="Второй снимок" value={b} onChange={(e) => setB(e.target.value)}>
                {list.map((s) => <option key={s.snapshot_id} value={s.snapshot_id}>{snapshotLabel(s)}</option>)}
              </Select>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[440px] text-left text-body">
                <thead className="text-caption text-ink-3">
                  <tr>
                    <th className="py-1.5 font-medium">Блок</th>
                    <th className="py-1.5 text-right font-medium">{name(a)}</th>
                    <th className="py-1.5 text-right font-medium">{name(b)}</th>
                    <th className="py-1.5 text-right font-medium">Разница</th>
                  </tr>
                </thead>
                <tbody className="tnum">
                  {rows.map(({ bl, x, y }) => {
                    const d = x != null && y != null ? Math.round((x - y) * 10) / 10 : null;
                    return (
                      <tr key={bl.id} className="border-t border-line">
                        <td className="py-2 text-ink">{bl.name}</td>
                        <td className="py-2 text-right text-ink">{x == null ? <span className="text-ink-3">нет данных</span> : formatScore(x)}</td>
                        <td className="py-2 text-right text-ink-2">{y == null ? <span className="text-ink-3">нет данных</span> : formatScore(y)}</td>
                        <td className={cn('py-2 text-right font-semibold', d == null || d === 0 ? 'text-ink-3' : d > 0 ? 'text-positive' : 'text-danger')}>
                          {d == null ? '—' : formatNumber(d, 1, { sign: true })}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Card>
    </section>
  );
}
