/**
 * Редактор карточки бизнеса (P04, P13): просмотр, правка, счётчик 800 знаков,
 * пометка источника текста (ИИ / шаблон / владелец).
 */
import { Bot, FileText, PenLine } from 'lucide-react';
import type { BusinessProfile } from '../contracts/generated';

type CardSource = BusinessProfile['card_source'];
import { CARD_MAX_LENGTH } from '../contracts/questionnaire';
import { Badge, CharCounter, Textarea } from '../design-system';

/** Источник текста: llm помечается «подготовлено ИИ» (LlmTextResult.used_fallback = false), template — шаблон. */
export function CardSourceBadge({ source }: { source: CardSource }) {
  if (source === 'llm') return <Badge tone="accent" icon={<Bot className="size-3" />}>Подготовлено ИИ</Badge>;
  if (source === 'user') return <Badge tone="neutral" icon={<PenLine className="size-3" />}>Отредактировано вами</Badge>;
  return <Badge tone="neutral" icon={<FileText className="size-3" />}>Шаблонный текст</Badge>;
}

export function CardEditor({
  text,
  editing,
  onChange,
  label = 'Текст карточки бизнеса',
}: {
  text: string;
  editing: boolean;
  onChange: (t: string) => void;
  label?: string;
}) {
  const over = text.length > CARD_MAX_LENGTH;
  return (
    <div>
      {editing ? (
        <Textarea
          aria-label={label}
          value={text}
          invalid={over}
          rows={8}
          onChange={(e) => onChange(e.target.value)}
          className="min-h-48"
        />
      ) : (
        <p className="rounded-[var(--radius-md)] border border-line bg-inset p-4 text-body-lg leading-relaxed whitespace-pre-wrap text-ink sm:p-5 sm:text-[16px]">
          {text || <span className="text-ink-3 italic">Текст пуст.</span>}
        </p>
      )}
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        <CharCounter value={text.length} max={CARD_MAX_LENGTH} />
        {over && (
          <span role="alert" className="text-caption text-danger">
            Сократите текст на {text.length - CARD_MAX_LENGTH} зн.
          </span>
        )}
      </div>
    </div>
  );
}
