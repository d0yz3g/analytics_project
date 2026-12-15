import { cn } from '../cn';

export function ProgressBar({ value, max, label, className }: { value: number; max: number; label: string; className?: string }) {
  const pct = max > 0 ? Math.min(100, Math.round((value / max) * 100)) : 0;
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={value}
      className={cn('h-1.5 w-full overflow-hidden rounded-full bg-white/[0.07]', className)}
    >
      <div
        className="h-full rounded-full bg-gradient-to-r from-cyan to-cyan-bright shadow-[0_0_12px_rgba(34,211,238,0.6)] transition-[width] duration-300"
        style={{ width: `${pct}%` }}
      />
    </div>
  );
}

export type StepState = 'done' | 'skipped' | 'current' | 'todo';

/** Девять точек шагов анкеты; по ним можно перейти к уже пройденному шагу. */
export function StepDots({
  states,
  onSelect,
  labels,
}: {
  states: StepState[];
  onSelect?: (index: number) => void;
  labels: string[];
}) {
  return (
    <ol className="flex items-center gap-1.5" aria-label="Шаги анкеты">
      {states.map((s, i) => {
        const clickable = onSelect && s !== 'todo' && s !== 'current';
        return (
          <li key={i} className="flex-1">
            <button
              type="button"
              disabled={!clickable}
              onClick={() => clickable && onSelect?.(i)}
              aria-current={s === 'current' ? 'step' : undefined}
              aria-label={`Шаг ${i + 1}: ${labels[i]}${s === 'done' ? ', отвечено' : s === 'skipped' ? ', пропущено' : ''}`}
              title={labels[i]}
              className={cn(
                'block h-1.5 w-full rounded-full transition-colors',
                s === 'done' && 'bg-cyan',
                s === 'skipped' && 'bg-neutral',
                s === 'current' && 'bg-cyan-bright shadow-[0_0_10px_rgba(34,211,238,0.7)]',
                s === 'todo' && 'bg-white/10',
                clickable && 'cursor-pointer hover:brightness-125',
              )}
            />
          </li>
        );
      })}
    </ol>
  );
}
