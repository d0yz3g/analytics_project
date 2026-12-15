/**
 * Отклонения (Anomaly) по группам R20: тревоги (против better), «лучше ожидаемого» (по better),
 * без оценки (better = null). Серьёзность — цвет, значок и подпись. Отклонение — сигнал, а не причина.
 * Раскладка карточки: заголовок на всю ширину, кнопки — отдельной строкой ниже (иначе на узкой колонке
 * заголовок ломался по одному слову в строке).
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, Sparkles, TrendingDown, TrendingUp } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api';
import { qk } from '../app/queries';
import type { Anomaly, Currency, ProblemType } from '../contracts/generated';
import { problemTitle } from '../contracts/labels';
import { Badge, Button, SeverityBadge, cn } from '../design-system';
import { formatPeriod, formatValue } from '../lib/format';
import { anomalyKind, type AnomalyKind, type Registry } from '../lib/indicators';

/** Какую диагностику предложить для показателя [допущение: таблица соответствий фронтенда]. */
export function problemFor(key: string): ProblemType | null {
  if (['revenue', 'units_sold', 'sales_count', 'avg_check', 'new_customers', 'active_customers'].includes(key)) return 'sales_drop';
  if (['profit', 'profit_margin_pct', 'gross_profit', 'gross_margin_pct'].includes(key)) return 'profit_drop';
  if (['cash_balance', 'months_of_cash', 'net_cash_flow', 'cash_in'].includes(key)) return 'cash_gap';
  if (['opex', 'cogs', 'cash_out', 'cost_to_revenue_pct', 'cogs_share_pct', 'tax'].includes(key)) return 'cost_growth';
  return null;
}

const ORDER = { high: 0, medium: 1, low: 2 };

export function splitAnomalies(items: Anomaly[], reg: Registry | undefined): Record<AnomalyKind, Anomaly[]> {
  const out: Record<AnomalyKind, Anomaly[]> = { alarm: [], better: [], neutral: [] };
  for (const a of [...items].sort((x, y) => y.period.localeCompare(x.period) || ORDER[x.severity] - ORDER[y.severity])) out[anomalyKind(a, reg)].push(a);
  return out;
}

export function AnomalyList({ items, currency, registry, limit }: { items: Anomaly[]; currency: Currency; registry: Registry | undefined; limit?: number }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const seen = useMutation({
    mutationFn: (id: string) => api.anomalies.seen(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.anomalies }),
  });
  const shown = limit ? items.slice(0, limit) : items;

  return (
    <ul className="flex flex-col gap-2.5">
      {shown.map((a) => {
        const reg = registry?.get(a.indicator_key);
        const kind = anomalyKind(a, registry);
        const problem = kind === 'alarm' ? problemFor(a.indicator_key) : null;
        const fmt = (v: number) => formatValue(v, reg?.unit ?? 'count', currency);
        const Icon = a.direction === 'down' ? TrendingDown : TrendingUp;
        const id = a.anomaly_id ?? `${a.indicator_key}-${a.period}`;
        return (
          <li
            key={id}
            className={cn(
              'rounded-[var(--radius-md)] border p-3.5 sm:p-4',
              kind === 'better' ? 'border-positive/25 bg-positive-soft' : a.seen_at ? 'border-line bg-white/[0.02]' : 'border-line-strong bg-white/[0.04]',
            )}
          >
            <div className="flex flex-wrap items-center gap-2">
              {kind === 'alarm' && <SeverityBadge severity={a.severity} />}
              {kind === 'better' && <Badge tone="positive" icon={<Sparkles className="size-3" />}>Лучше ожидаемого</Badge>}
              {kind === 'neutral' && <Badge tone="neutral">Без оценки</Badge>}
              <span className="text-caption text-ink-3">{formatPeriod(a.period)}</span>
              {!a.seen_at && <Badge tone="accent">Новое</Badge>}
            </div>
            <p className="mt-2 flex items-start gap-1.5 text-[15px] leading-snug font-semibold text-ink">
              <Icon className={cn('mt-0.5 size-4 shrink-0', kind === 'better' ? 'text-positive' : kind === 'alarm' ? (a.direction === 'down' ? 'text-danger' : 'text-warning') : 'text-ink-3')} aria-hidden />
              <span className="min-w-0">
                {reg?.name_ru ?? a.indicator_key}: {a.direction === 'down' ? 'ниже' : 'выше'} ожидаемого
              </span>
            </p>
            <p className="tnum mt-0.5 text-body text-ink-2">
              Факт <span className="font-semibold text-ink">{fmt(a.actual)}</span> · ожидалось {fmt(a.expected_low)} — {fmt(a.expected_high)}
            </p>
            {(problem || !a.seen_at) && (
              <div className="mt-3 flex flex-wrap gap-2">
                {problem && (
                  <Button
                    variant="secondary"
                    size="sm"
                    iconRight={<ArrowRight className="size-4" />}
                    onClick={() => {
                      if (!a.seen_at && a.anomaly_id) seen.mutate(a.anomaly_id);
                      navigate(`/diagnosis?type=${problem}&period=${a.period}${a.anomaly_id ? `&anomaly=${a.anomaly_id}` : ''}`);
                    }}
                  >
                    {problemTitle(problem)}: разобрать
                  </Button>
                )}
                {!a.seen_at && a.anomaly_id && (
                  <Button variant="ghost" size="sm" onClick={() => seen.mutate(a.anomaly_id!)} disabled={seen.isPending}>
                    Просмотрено
                  </Button>
                )}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}
