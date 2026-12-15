import { Check } from 'lucide-react';
import { cn } from '../cn';

interface OptionCardProps {
  label: string;
  hint?: string;
  selected: boolean;
  disabled?: boolean;
  /** single — радиокнопка, multi — флажок (для чтения с экрана). */
  kind: 'single' | 'multi';
  onToggle: () => void;
}

/** Карточка варианта ответа (Ч10, «Option Chips»: активная — циановая рамка и отметка). */
export function OptionCard({ label, hint, selected, disabled, kind, onToggle }: OptionCardProps) {
  return (
    <button
      type="button"
      role={kind === 'single' ? 'radio' : 'checkbox'}
      aria-checked={selected}
      disabled={disabled}
      onClick={onToggle}
      className={cn(
        'group relative flex w-full items-start gap-3 rounded-[var(--radius-md)] border p-3.5 text-left transition-all sm:p-4',
        selected
          ? 'border-cyan bg-cyan-soft shadow-[0_0_20px_rgba(6,182,212,0.18)]'
          : 'border-line bg-white/[0.03] hover:border-line-strong hover:bg-white/[0.05]',
        disabled && 'cursor-not-allowed opacity-45 hover:border-line hover:bg-white/[0.03]',
      )}
    >
      <span
        aria-hidden
        className={cn(
          'mt-0.5 grid size-5 shrink-0 place-items-center border transition-colors',
          kind === 'single' ? 'rounded-full' : 'rounded-[5px]',
          selected ? 'border-cyan bg-cyan text-[#00242c]' : 'border-white/25 bg-transparent',
        )}
      >
        {selected && <Check className="size-3.5" strokeWidth={3} />}
      </span>
      <span className="min-w-0">
        <span className={cn('block text-h3 font-medium', selected ? 'text-ink' : 'text-ink')}>{label}</span>
        {hint && <span className="mt-0.5 block text-body text-ink-2">{hint}</span>}
      </span>
    </button>
  );
}
