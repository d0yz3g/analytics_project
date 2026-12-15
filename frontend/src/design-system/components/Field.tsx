import { Eye, EyeOff } from 'lucide-react';
import { useId, useState, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react';
import { cn } from '../cn';

const control =
  'w-full rounded-[var(--radius-md)] border bg-inset text-ink placeholder:text-ink-3 transition-[border-color,box-shadow] outline-none ' +
  'focus:border-cyan focus:shadow-[0_0_0_3px_rgba(6,182,212,0.15)] disabled:opacity-60';

function borderFor(error?: string | null) {
  return error ? 'border-danger/70' : 'border-line-strong';
}

interface FieldShellProps {
  label: ReactNode;
  hint?: ReactNode;
  error?: string | null;
  aside?: ReactNode;
  children: (ids: { id: string; describedBy?: string }) => ReactNode;
  className?: string;
}

/** Поле формы: подпись, подсказка, ошибка; связи aria проставляются автоматически. */
export function Field({ label, hint, error, aside, children, className }: FieldShellProps) {
  const id = useId();
  const hintId = hint ? `${id}-hint` : undefined;
  const errId = error ? `${id}-err` : undefined;
  const describedBy = [errId, hintId].filter(Boolean).join(' ') || undefined;
  return (
    <div className={cn('flex flex-col gap-1.5', className)}>
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="text-[13px] font-medium text-ink">
          {label}
        </label>
        {aside && <span className="text-caption text-ink-3">{aside}</span>}
      </div>
      {children({ id, describedBy })}
      {error && (
        <p id={errId} role="alert" className="text-caption text-danger">
          {error}
        </p>
      )}
      {hint && !error && (
        <p id={hintId} className="text-caption text-ink-3">
          {hint}
        </p>
      )}
    </div>
  );
}

type InputProps = InputHTMLAttributes<HTMLInputElement> & { invalid?: boolean; leading?: ReactNode };

export function TextInput({ invalid, leading, className, ...rest }: InputProps) {
  return (
    <div className="relative">
      {leading && <span className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-ink-3">{leading}</span>}
      <input
        aria-invalid={invalid || undefined}
        className={cn(control, 'h-11 px-3 text-sm', leading ? 'pl-10' : null, borderFor(invalid ? 'x' : null), className)}
        {...rest}
      />
    </div>
  );
}

export function PasswordInput({ invalid, leading, className, ...rest }: InputProps) {
  const [shown, setShown] = useState(false);
  return (
    <div className="relative">
      {leading && <span className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-ink-3">{leading}</span>}
      <input
        type={shown ? 'text' : 'password'}
        aria-invalid={invalid || undefined}
        className={cn(control, 'h-11 px-3 pr-11 text-sm', leading ? 'pl-10' : null, borderFor(invalid ? 'x' : null), className)}
        {...rest}
      />
      <button
        type="button"
        onClick={() => setShown((s) => !s)}
        aria-label={shown ? 'Скрыть пароль' : 'Показать пароль'}
        className="absolute inset-y-0 right-0 grid w-11 place-items-center text-ink-3 hover:text-ink"
      >
        {shown ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
      </button>
    </div>
  );
}

export function Select({ invalid, className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement> & { invalid?: boolean }) {
  return (
    <select
      aria-invalid={invalid || undefined}
      className={cn(control, 'h-11 appearance-none bg-[length:16px] bg-[right_12px_center] bg-no-repeat px-3 pr-9 text-sm', borderFor(invalid ? 'x' : null), className)}
      style={{
        backgroundImage:
          "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%2394a3b8' stroke-width='2'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")",
      }}
      {...rest}
    >
      {children}
    </select>
  );
}

export function Textarea({ invalid, className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement> & { invalid?: boolean }) {
  return (
    <textarea
      aria-invalid={invalid || undefined}
      className={cn(control, 'min-h-32 resize-y p-3 text-body-lg leading-relaxed', borderFor(invalid ? 'x' : null), className)}
      {...rest}
    />
  );
}
