/**
 * Варианты ответа на один вопрос анкеты. Используется в P03 (шаги) и P13 (редактирование).
 * value: undefined — нет выбора, null — «Затрудняюсь ответить», string | string[] — коды.
 */
import type { Question } from '../contracts/questionnaire';
import { OptionCard, cn } from '../design-system';

export type AnswerValue = string | string[] | null | undefined;

export function toggleOption(question: Question, value: AnswerValue, code: string): AnswerValue {
  if (question.kind === 'single') return code;
  const current = Array.isArray(value) ? value : [];
  if (current.includes(code)) return current.filter((c) => c !== code);
  if (current.length >= question.max) return current;
  // Сохраняем порядок вариантов из справочника, чтобы ответ был стабильным.
  const next = new Set([...current, code]);
  return question.options.map((o) => o.code).filter((c) => next.has(c));
}

export function QuestionOptions({
  question,
  value,
  onChange,
  compact = false,
}: {
  question: Question;
  value: AnswerValue;
  onChange: (v: AnswerValue) => void;
  compact?: boolean;
}) {
  const selected = Array.isArray(value) ? value : typeof value === 'string' ? [value] : [];
  const limitReached = question.kind === 'multi' && selected.length >= question.max;

  return (
    <div>
      <div
        role={question.kind === 'single' ? 'radiogroup' : 'group'}
        aria-label={question.title}
        className={cn('grid gap-2.5 sm:gap-3', compact ? 'sm:grid-cols-2 xl:grid-cols-3' : 'sm:grid-cols-2')}
      >
        {question.options.map((o) => {
          const isSel = selected.includes(o.code);
          return (
            <OptionCard
              key={o.code}
              kind={question.kind}
              label={o.label}
              hint={compact ? undefined : o.hint}
              selected={isSel}
              disabled={!isSel && limitReached}
              onToggle={() => onChange(toggleOption(question, value, o.code))}
            />
          );
        })}
      </div>
      {question.kind === 'multi' && (
        <p className="mt-3 text-body text-ink-2" aria-live="polite">
          Выбрано {selected.length} из {question.max}
          {limitReached && question.max < question.options.length && (
            <span className="text-warning"> · достигнут предел, снимите отметку, чтобы выбрать другой вариант</span>
          )}
        </p>
      )}
    </div>
  );
}
