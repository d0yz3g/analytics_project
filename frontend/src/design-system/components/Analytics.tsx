/**
 * Аналитические компоненты Ч10: карточка показателя (KPI), бейдж динамики,
 * бейдж серьёзности отклонения (цвет + значок + подпись, не только цвет).
 */
import { AlertOctagon, AlertTriangle, ArrowDownRight, ArrowUpRight, Info, Minus } from 'lucide-react';
import type { ReactNode } from 'react';
import { cn } from '../cn';
import { Sparkline } from '../charts/Sparkline';
import { InsufficientData } from './States';

export type Trend = 'good' | 'bad' | 'neutral';

export function DeltaBadge({ text, direction, trend, title }: { text: string; direction: 'up' | 'down' | 'flat'; trend: Trend; title?: string }) {
  const Icon = direction === 'up' ? ArrowUpRight : direction === 'down' ? ArrowDownRight : Minus;
  return (
    <span
      title={title}
      className={cn(
        'tnum inline-flex items-center gap-0.5 rounded-full px-2 py-0.5 text-caption font-semibold whitespace-nowrap',
        trend === 'good' && 'bg-positive-soft text-positive',
        trend === 'bad' && 'bg-danger-soft text-danger',
        trend === 'neutral' && 'bg-white/5 text-ink-2',
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {text}
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: 'low' | 'medium' | 'high' }) {
  const map = {
    high: { cls: 'bg-danger-soft text-danger border-danger/30', icon: AlertOctagon, label: 'Высокая' },
    medium: { cls: 'bg-warning-soft text-warning border-warning/30', icon: AlertTriangle, label: 'Средняя' },
    low: { cls: 'bg-info-soft text-info border-info/30', icon: Info, label: 'Низкая' },
  }[severity];
  const Icon = map.icon;
  return (
    <span className={cn('inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-caption font-semibold whitespace-nowrap', map.cls)}>
      <Icon className="size-3" aria-hidden />
      {map.label}
    </span>
  );
}

export function KpiCard({
  label,
  hint,
  value,
  delta,
  sub,
  spark,
  icon,
  missing,
  onClick,
}: {
  label: string;
  /** Подсказка к названию (формула показателя formula_ru из реестра). */
  hint?: string;
  value: string | null;
  delta?: ReactNode;
  sub?: ReactNode;
  spark?: number[];
  icon?: ReactNode;
  missing?: string;
  onClick?: () => void;
}) {
  const Tag = onClick ? 'button' : 'div';
  return (
    <Tag
      {...(onClick ? { type: 'button' as const, onClick } : {})}
      className={cn(
        'glass flex min-w-0 flex-col gap-2 rounded-[var(--radius-lg)] p-4 text-left sm:p-5',
        onClick && 'transition-transform hover:-translate-y-0.5 hover:border-line-accent',
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <span className="label-caps leading-snug" title={hint}>
          {label}
          {hint && <Info className="ml-1 inline size-3 align-[-1px] text-ink-3" aria-hidden />}
        </span>
        {icon && <span className="grid size-8 shrink-0 place-items-center rounded-[8px] bg-cyan-soft text-cyan-bright" aria-hidden>{icon}</span>}
      </div>
      {value === null ? (
        <div className="py-1.5">
          <InsufficientData />
          {missing && <p className="mt-1.5 text-caption text-ink-3">{missing}</p>}
        </div>
      ) : (
        <>
          <span className="tnum text-[26px] leading-tight font-bold tracking-tight whitespace-nowrap text-ink sm:text-[28px]">{value}</span>
          <div className="mt-auto flex flex-wrap items-end justify-between gap-2">
            <div className="flex min-w-0 flex-col gap-1">
              {delta}
              {sub && <span className="text-caption text-ink-3">{sub}</span>}
            </div>
            {spark && <Sparkline values={spark} />}
          </div>
        </>
      )}
    </Tag>
  );
}
