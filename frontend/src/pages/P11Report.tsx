/**
 * P11. Отчёт диагностики (Ч2) — рендер контракта Report (GET /diagnoses/{id}/report), а не сборка из Diagnosis.
 * Тексты, ключевые числа и их форматы — как пришли от модуля reporting (Ч9): фронтенд их не переформатирует.
 * Подписи значений на графиках тоже берутся из trace[].displays того же факта.
 * Отчёт строится по запросу; ошибка сверки чисел — 500 internal_error, тогда показываем ошибку и повтор.
 */
import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, Bot, ClipboardCheck, FileText, Lightbulb, RefreshCw, ScrollText, ShieldCheck, Target } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import { api } from '../api';
import { qk } from '../app/queries';
import type { Report } from '../contracts/generated';
import { CONFIDENCE_LABELS, problemTitle } from '../contracts/labels';
import { Badge, Button, Card, DivergingBars, ErrorState, PageHeader, SeverityBadge, ShareBars, Skeleton, cn } from '../design-system';
import { formatDateTime, formatInt, formatPeriod } from '../lib/format';

export function P11Report() {
  const { id = '' } = useParams();
  const q = useQuery({ queryKey: qk.report(id), queryFn: () => api.diagnoses.report(id) });

  if (q.isPending)
    return (
      <div role="status" aria-label="Формируем отчёт" className="flex flex-col gap-4">
        <PageHeader title="Отчёт диагностики" subtitle="Формируем отчёт и сверяем числа текста с расчётом…" />
        <Skeleton className="h-40" />
        <Skeleton className="h-64" />
      </div>
    );
  if (q.isError)
    return (
      <>
        <PageHeader title="Отчёт диагностики" />
        <Card>
          <ErrorState title="Отчёт не построен" message={q.error.message} onRetry={() => q.refetch()} />
          <div className="flex justify-center pb-4">
            <Link to="/diagnosis"><Button variant="secondary">К выбору диагностики</Button></Link>
          </div>
        </Card>
      </>
    );
  return <ReportView r={q.data} />;
}

const CONF_TONE = { high: 'positive', medium: 'warning', low: 'neutral' } as const;
const STATUS_TONE = { confirmed: 'danger', expected_change: 'info', not_significant: 'neutral', no_deterioration: 'positive', insufficient_history: 'neutral' } as const;

/** Подпись числа графика — отображение того же факта из trace (как у Ч9). */
function displayOf(r: Report, factId: string): string | null {
  return r.trace.find((t) => t.fact_id === factId)?.displays[0] ?? null;
}

function ReportView({ r }: { r: Report }) {
  const llm = r.generator.mode === 'llm';
  return (
    <>
      <PageHeader
        title={r.title_ru}
        subtitle={`${problemTitle(r.problem_type)} · ${formatPeriod(r.period)} в сравнении с периодом «${formatPeriod(r.baseline_period)}»${r.baseline_kind ? ` (${r.baseline_kind === 'prev_period' ? 'предыдущий месяц' : 'тот же месяц год назад'})` : ''}`}
        eyebrow={
          <div className="flex flex-wrap items-center gap-2">
            {r.status && <Badge tone={STATUS_TONE[r.status.code]}>{r.status.label_ru}</Badge>}
            {r.status?.severity && <SeverityBadge severity={r.status.severity} />}
            <span className="text-caption text-ink-3">{formatDateTime(r.created_at)}</span>
          </div>
        }
      />

      {/* Главный вывод */}
      <Card className="mb-5">
        <p className="label-caps mb-1.5">Главный вывод</p>
        <p className="text-body-lg leading-relaxed text-ink">{r.summary_ru}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          {llm ? (
            <Badge tone="accent" icon={<Bot className="size-3" />}>Подготовлено ИИ</Badge>
          ) : (
            <Badge tone="neutral" icon={<FileText className="size-3" />}>Шаблонный текст</Badge>
          )}
          {r.verification.ok && (
            <Badge tone="positive" icon={<ShieldCheck className="size-3" />}>
              Числа сверены с расчётом: {formatInt(r.verification.numbers_verified)} из {formatInt(r.verification.numbers_total)}
            </Badge>
          )}
        </div>
        {r.key_numbers.length > 0 && (
          <dl className="mt-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
            {r.key_numbers.map((k) => (
              <div key={k.id} className="rounded-[var(--radius-md)] border border-line bg-white/[0.03] p-3">
                <dt className="text-caption text-ink-3">{k.label_ru}</dt>
                <dd className={cn('tnum mt-0.5 text-[20px] leading-tight font-bold sm:text-[22px]', k.value < 0 && k.id.includes('change') ? 'text-danger' : 'text-ink')}>{k.display_ru}</dd>
              </div>
            ))}
          </dl>
        )}
      </Card>

      {(r.sections.length > 0 || r.charts.length > 0) && (
        <div className="grid gap-5 xl:grid-cols-2">
          {r.sections.map((s) => (
            <Card key={s.id} title={s.title_ru} className={s.kind === 'data_notes' ? 'xl:col-span-2' : undefined}>
              <div className="flex flex-col gap-2">
                {s.paragraphs.map((p) => (
                  <p key={p.id} className="text-body-lg leading-relaxed text-ink-2">{p.text_ru}</p>
                ))}
              </div>
              {s.kind === 'breakdown' &&
                r.charts
                  .filter((c) => c.kind === 'waterfall')
                  .map((c) => (
                    <div key={c.id} className="mt-4">
                      <p className="mb-2 text-caption font-semibold text-ink-3">{c.title_ru}</p>
                      <DivergingBars title={c.title_ru} items={c.points.map((pt) => ({ label: pt.label_ru, value: pt.value, valueText: displayOf(r, pt.fact_id) ?? '—' }))} />
                    </div>
                  ))}
            </Card>
          ))}
          {r.charts
            .filter((c) => c.kind !== 'waterfall' || !r.sections.some((s) => s.kind === 'breakdown'))
            .map((c) => {
              const max = Math.max(...c.points.map((p) => Math.abs(p.value)), 1);
              return (
                <Card key={c.id} title={c.title_ru}>
                  {c.kind === 'waterfall' || c.points.some((pt) => pt.value < 0) ? (
                    <DivergingBars title={c.title_ru} items={c.points.map((pt) => ({ label: pt.label_ru, value: pt.value, valueText: displayOf(r, pt.fact_id) ?? '—' }))} />
                  ) : (
                    <ShareBars title={c.title_ru} items={c.points.map((pt) => ({ label: pt.label_ru, value: (Math.abs(pt.value) / max) * 100, valueText: displayOf(r, pt.fact_id) ?? '—' }))} />
                  )}
                </Card>
              );
            })}
        </div>
      )}

      <Card className="mt-5" icon={<Lightbulb className="size-[18px]" />} title="Гипотезы причин" subtitle={r.disclaimer_ru}>
        {r.hypotheses.length === 0 ? (
          <p className="text-body text-ink-3">Подходящих гипотез не найдено: разделы выше показывают, где искать.</p>
        ) : (
          <ol className="grid gap-3 lg:grid-cols-2">
            {r.hypotheses.map((h, i) => (
              <li key={h.code} className="flex flex-col rounded-[var(--radius-md)] border border-line bg-white/[0.03] p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="label-caps">Гипотеза {i + 1}</span>
                  <Badge tone={CONF_TONE[h.confidence]}>Уверенность: {h.confidence_ru || CONFIDENCE_LABELS[h.confidence]}</Badge>
                </div>
                <p className="mt-1.5 text-[15px] font-semibold text-ink">{h.title_ru}</p>
                <p className="mt-1 text-body text-ink-2">{h.text_ru}</p>
                {h.evidence_ru.length > 0 && (
                  <>
                    <p className="mt-2 text-caption font-semibold text-ink-3">Доводы из данных</p>
                    <ul className="mt-0.5 list-disc pl-4 text-body text-ink-2 marker:text-ink-3">
                      {h.evidence_ru.map((e) => <li key={e}>{e}</li>)}
                    </ul>
                  </>
                )}
                {h.checks_ru.length > 0 && (
                  <>
                    <p className="mt-2 text-caption font-semibold text-ink-3">Что проверить</p>
                    <ul className="mt-0.5 text-body text-ink-accent">
                      {h.checks_ru.map((c) => <li key={c}>{c}</li>)}
                    </ul>
                  </>
                )}
                <p className="mt-auto pt-2 text-caption text-ink-3">{h.confidence_hint_ru}</p>
              </li>
            ))}
          </ol>
        )}
      </Card>

      <div className="mt-5 grid gap-5 xl:grid-cols-2">
        <Card icon={<ClipboardCheck className="size-[18px]" />} title="Что проверить">
          <ul className="flex flex-col gap-1.5 text-body text-ink-2">
            {r.checks.map((c, i) => (
              <li key={i} className="flex gap-2">
                <span className="tnum text-ink-3">{i + 1}.</span>
                {c.text_ru}
              </li>
            ))}
          </ul>
        </Card>
        <Card icon={<ScrollText className="size-[18px]" />} title="Словарь">
          <ul className="flex flex-col gap-1.5 text-body text-ink-2">
            {r.glossary.map((g) => <li key={g}>{g}</li>)}
          </ul>
          {r.profile_card && (
            <details className="mt-3 text-body text-ink-2">
              <summary className="cursor-pointer font-medium text-ink">Учтён профиль бизнеса</summary>
              <p className="mt-1.5">{r.profile_card}</p>
            </details>
          )}
        </Card>
      </div>

      <div className="mt-6 flex flex-col gap-2 sm:flex-row sm:justify-between">
        <Link to="/dashboard"><Button variant="secondary" icon={<ArrowLeft className="size-4" />} block>На главную</Button></Link>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Link to="/diagnosis"><Button variant="secondary" icon={<RefreshCw className="size-4" />} block>Другая диагностика</Button></Link>
          <Link to="/wheel"><Button icon={<Target className="size-4" />} block>К колесу баланса</Button></Link>
        </div>
      </div>
      <p className="mt-4 text-center text-caption text-ink-3">Суммы в валюте компании ({r.currency}). Расчёт выполнен системой; текст только формулирует результат.</p>
    </>
  );
}
