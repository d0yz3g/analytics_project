/**
 * Общие состояния интерфейса (Ч2, раздел 3): Loading, Error, Empty, Insufficient data, уведомления.
 * Правило: отсутствие данных не равно нулю; ошибка всегда даёт следующее действие.
 */
import { AlertTriangle, CheckCircle2, Info, Loader2, RotateCw, SearchX, type LucideIcon } from 'lucide-react';
import type { ReactNode } from 'react';
import { cn } from '../cn';
import { Button } from './Button';

export function LoadingState({ label = 'Загрузка…', className }: { label?: string; className?: string }) {
  return (
    <div role="status" aria-live="polite" className={cn('flex items-center justify-center gap-3 py-12 text-ink-2', className)}>
      <Loader2 className="size-5 animate-spin text-cyan-bright" aria-hidden />
      <span>{label}</span>
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn('animate-pulse rounded-[var(--radius-md)] bg-white/[0.06]', className)} />;
}

export function ErrorState({
  title = 'Не удалось загрузить данные',
  message,
  onRetry,
  className,
}: {
  title?: string;
  message?: string;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div role="alert" className={cn('flex flex-col items-center gap-3 py-10 text-center', className)}>
      <span className="grid size-12 place-items-center rounded-full bg-danger-soft text-danger">
        <AlertTriangle className="size-6" aria-hidden />
      </span>
      <div>
        <p className="text-h3 font-semibold text-ink">{title}</p>
        {message && <p className="mt-1 text-body text-ink-2">{message}</p>}
      </div>
      {onRetry && (
        <Button variant="secondary" size="sm" icon={<RotateCw className="size-4" />} onClick={onRetry}>
          Повторить
        </Button>
      )}
    </div>
  );
}

export function EmptyState({
  icon: Icon = SearchX,
  title,
  message,
  action,
  className,
}: {
  icon?: LucideIcon;
  title: string;
  message?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn('flex flex-col items-center gap-3 py-10 text-center', className)}>
      <span className="grid size-12 place-items-center rounded-full bg-cyan-soft text-cyan-bright">
        <Icon className="size-6" aria-hidden />
      </span>
      <div className="max-w-md">
        <p className="text-h3 font-semibold text-ink">{title}</p>
        {message && <p className="mt-1 text-body text-ink-2">{message}</p>}
      </div>
      {action}
    </div>
  );
}

/** «Недостаточно данных»: серый пунктир, никогда не ноль (Ч10, раздел 4.2). */
export function InsufficientData({ what, className }: { what?: string; className?: string }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border border-dashed border-neutral/60 px-2.5 py-0.5 text-caption font-medium text-ink-3',
        className,
      )}
    >
      Недостаточно данных{what ? `: ${what}` : ''}
    </span>
  );
}

type NoticeTone = 'info' | 'warning' | 'success' | 'danger';
const noticeStyle: Record<NoticeTone, { cls: string; icon: LucideIcon }> = {
  info: { cls: 'border-info/25 bg-info-soft text-info', icon: Info },
  warning: { cls: 'border-warning/30 bg-warning-soft text-warning', icon: AlertTriangle },
  success: { cls: 'border-positive/30 bg-positive-soft text-positive', icon: CheckCircle2 },
  danger: { cls: 'border-danger/30 bg-danger-soft text-danger', icon: AlertTriangle },
};

export function Notice({
  tone = 'info',
  title,
  children,
  action,
  className,
}: {
  tone?: NoticeTone;
  title?: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  const { cls, icon: Icon } = noticeStyle[tone];
  return (
    <div
      role={tone === 'danger' ? 'alert' : 'status'}
      className={cn('flex flex-wrap items-start gap-x-3 gap-y-2 rounded-[var(--radius-md)] border px-3.5 py-3', cls, className)}
    >
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="min-w-[12rem] flex-1 text-body">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className="text-ink-2">{children}</div>}
      </div>
      {action}
    </div>
  );
}
