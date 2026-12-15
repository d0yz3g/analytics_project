import { Activity } from 'lucide-react';
import type { ReactNode } from 'react';
import { cn } from '../cn';

export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <span className="grid size-9 place-items-center rounded-[var(--radius-md)] bg-gradient-to-br from-cyan to-teal text-[#00242c] shadow-[var(--shadow-glow)]">
        <Activity className="size-5" strokeWidth={2.5} aria-hidden />
      </span>
      {!compact && (
        <span className="leading-none">
          <span className="block text-[17px] font-bold tracking-tight text-ink">Pulse</span>
          <span className="mt-0.5 block text-[10px] font-semibold tracking-[0.12em] text-cyan-bright uppercase">мониторинг бизнеса</span>
        </span>
      )}
    </span>
  );
}

export function PageHeader({
  title,
  subtitle,
  eyebrow,
  actions,
  className,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  eyebrow?: ReactNode;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <header className={cn('mb-5 flex flex-col gap-3 sm:mb-6 sm:flex-row sm:items-end sm:justify-between', className)}>
      <div className="min-w-0">
        {eyebrow && <div className="mb-2">{eyebrow}</div>}
        <h1 className="text-[22px] leading-tight font-semibold text-ink sm:text-h1">{title}</h1>
        {subtitle && <p className="mt-1 max-w-2xl text-body-lg text-ink-2">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

/** Переключатель-сегменты (вкладки «Вход / Регистрация», периоды и т. п.). */
export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { value: T; label: string; icon?: ReactNode }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div role="tablist" aria-label={label} className="flex max-w-full overflow-x-auto rounded-[var(--radius-md)] border border-line bg-inset p-1 [scrollbar-width:none]">
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button
            key={o.value}
            role="tab"
            type="button"
            aria-selected={active}
            onClick={() => onChange(o.value)}
            className={cn(
              'flex h-9 flex-1 items-center justify-center gap-2 shrink-0 rounded-[8px] px-2.5 text-[13px] sm:px-3 font-semibold whitespace-nowrap transition-colors',
              active
                ? 'bg-cyan-soft text-cyan-bright shadow-[inset_0_0_0_1px_rgba(6,182,212,0.4)]'
                : 'text-ink-2 hover:bg-white/5 hover:text-ink',
            )}
          >
            {o.icon}
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

export function CharCounter({ value, max }: { value: number; max: number }) {
  const over = value > max;
  const near = !over && value > max * 0.9;
  return (
    <span className={cn('tnum text-caption', over ? 'text-danger' : near ? 'text-warning' : 'text-ink-3')} aria-live="polite">
      {value} / {max} знаков
    </span>
  );
}
