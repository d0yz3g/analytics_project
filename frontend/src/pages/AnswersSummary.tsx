/** Краткий список девяти ответов (P04 и P13). Без условных баллов: самооценки в системе нет. */
import { QUESTIONS, describeAnswer, isAnswered, type ProfileAnswers } from '../contracts/questionnaire';

import { cn } from '../design-system';

export function AnswersSummary({ answers, onEdit }: { answers: ProfileAnswers; onEdit?: (step: number) => void }) {
  return (
    <dl className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
      {QUESTIONS.map((q) => {
        const answered = isAnswered(answers, q.key);
        const skipped = answered && answers[q.key] === null;
        return (
          <div key={q.key} className="rounded-[var(--radius-md)] border border-line bg-white/[0.03] p-3.5">
            <dt className="flex items-center justify-between gap-2">
              <span className="text-caption font-medium text-ink-3">
                {q.step}. {q.blockName}
              </span>
              {onEdit && (
                <button
                  type="button"
                  onClick={() => onEdit(q.step)}
                  className="text-caption font-medium text-ink-accent hover:underline"
                  aria-label={`Изменить ответ: ${q.blockName}`}
                >
                  Изменить
                </button>
              )}
            </dt>
            <dd className={cn('mt-1 text-[13.5px] font-medium', skipped || !answered ? 'text-ink-3 italic' : 'text-ink')}>
              {describeAnswer(q, answers[q.key], answered)}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}
