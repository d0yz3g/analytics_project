import type { HTMLAttributes, ReactNode } from 'react';
import { cn } from '../cn';

interface CardProps extends Omit<HTMLAttributes<HTMLElement>, 'title'> {
  title?: ReactNode;
  subtitle?: ReactNode;
  icon?: ReactNode;
  actions?: ReactNode;
  padded?: boolean;
  as?: 'section' | 'div' | 'article';
}

/** Стеклянная карточка (Ч10: glass-card, радиус 16px, отступ 24/16px). */
export function Card({ title, subtitle, icon, actions, padded = true, as: Tag = 'section', className, children, ...rest }: CardProps) {
  return (
    <Tag className={cn('glass min-w-0 rounded-[var(--radius-lg)]', padded && 'p-4 sm:p-6', className)} {...rest}>
      {(title || actions) && (
        <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-3">
            {icon && (
              <span className="grid size-9 shrink-0 place-items-center rounded-full bg-cyan-soft text-cyan-bright" aria-hidden>
                {icon}
              </span>
            )}
            <div className="min-w-0">
              {title && <h2 className="text-h2 font-semibold text-ink">{title}</h2>}
              {subtitle && <p className="mt-0.5 text-body text-ink-2">{subtitle}</p>}
            </div>
          </div>
          {actions && <div className="flex max-w-full min-w-0 flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      {children}
    </Tag>
  );
}
