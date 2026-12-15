/**
 * P13. Профиль бизнеса (Ч2): просмотр и правка девяти ответов и карточки, версии профиля.
 * R13: завершённая версия неизменяема — PUT /profile/answers и PUT /profile/card создают новые версии.
 * Если изменены и ответы, и карточка, получится две версии подряд (ответы, затем карточка).
 * Из макета убраны «веса блоков» и баллы: самооценки и условных баллов в системе нет.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, CircleHelp, History, PenLine, RefreshCw, RotateCcw, Save, ScrollText, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import { qk, useProfile } from '../app/queries';
import { CARD_MAX_LENGTH, QUESTIONS, describeAnswer, isAnswered, validateAnswer, type Question } from '../contracts/questionnaire';
import type { BusinessProfile } from '../contracts/generated';
import type { ProfileAnswers } from '../contracts/questionnaire';

type CardSource = BusinessProfile['card_source'];
import { Badge, Button, Card, ErrorState, LoadingState, Notice, PageHeader, Skeleton, cn } from '../design-system';
import { formatDateTime } from '../lib/format';
import { CardEditor, CardSourceBadge } from './CardEditor';
import { QuestionOptions, type AnswerValue } from './QuestionOptions';

export function P13ProfileSettings() {
  const profile = useProfile();
  const [savedVersion, setSavedVersion] = useState<number | null>(null);

  // Подсказка исчезает через несколько секунд после сохранения.
  useEffect(() => {
    if (savedVersion === null) return;
    const t = setTimeout(() => setSavedVersion(null), 6000);
    return () => clearTimeout(t);
  }, [savedVersion]);

  if (profile.isPending) return <LoadingState label="Загружаем профиль…" />;
  if (profile.isError)
    return (
      <Card>
        <ErrorState message={profile.error.message} onRetry={() => profile.refetch()} />
      </Card>
    );
  if (!profile.data) return null; // охранник RequireProfile не допустит
  return <ProfileEditor key={profile.data.version} profile={profile.data} savedVersion={savedVersion} onSaved={setSavedVersion} />;
}

function ProfileEditor({
  profile,
  savedVersion,
  onSaved,
}: {
  profile: BusinessProfile;
  savedVersion: number | null;
  onSaved: (v: number) => void;
}) {
  const qc = useQueryClient();
  const [answers, setAnswers] = useState<ProfileAnswers>(profile.answers);
  const [cardText, setCardText] = useState(profile.card_text);
  const [cardSource, setCardSource] = useState<CardSource>(profile.card_source);
  const [editingCard, setEditingCard] = useState(false);
  const [openBlock, setOpenBlock] = useState<string | null>(null);

  const answersDirty = JSON.stringify(answers) !== JSON.stringify(profile.answers);
  const cardDirty = cardText !== profile.card_text;
  const dirty = answersDirty || cardDirty;
  const [cardStale, setCardStale] = useState(false);

  // Карточка формируется по сохранённым ответам (POST /profile/card/generate без тела),
  // поэтому при изменённых ответах сначала сохраняем их.
  const regenerate = useMutation({
    mutationFn: async () => {
      if (answersDirty) {
        const p = await api.profile.putAnswers({ answers });
        qc.setQueryData(qk.profile, p);
      }
      return api.profile.generateCard();
    },
    onSuccess: (r) => {
      setCardText(r.card_text);
      setCardSource(r.card_source);
      setCardStale(false);
      qc.invalidateQueries({ queryKey: qk.versions });
    },
  });

  const save = useMutation({
    mutationFn: async () => {
      let p = profile;
      if (answersDirty) p = await api.profile.putAnswers({ answers });
      if (cardText.trim() !== p.card_text) p = await api.profile.putCard({ card_text: cardText.trim(), card_source: cardSource });
      return p;
    },
    onSuccess: (p) => {
      onSaved(p.version);
      qc.setQueryData(qk.profile, p);
      qc.invalidateQueries({ queryKey: qk.versions });
      qc.invalidateQueries({ queryKey: qk.wheelList });
    },
  });

  const reset = () => {
    setAnswers(profile.answers);
    setCardText(profile.card_text);
    setCardSource(profile.card_source);
    setCardStale(false);
    setOpenBlock(null);
    setEditingCard(false);
  };

  const over = cardText.length > CARD_MAX_LENGTH;

  return (
    <div className={cn(dirty && 'pb-28 lg:pb-24')}>
      <PageHeader
        title="Профиль бизнеса"
        subtitle="Ответы анкеты и карточка бизнеса. По ним система выбирает разрезы, учитывает сезонность и подбирает гипотезы."
        eyebrow={
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="accent">Версия {profile.version}</Badge>
            <span className="text-caption text-ink-3">Обновлено {formatDateTime(profile.updated_at)}</span>
          </div>
        }
      />

      {savedVersion !== null && (
        <Notice tone="success" className="mb-5" title={`Сохранена версия ${savedVersion}`}>
          Новые расчёты колеса и диагностики будут опираться на эту версию. Прежние версии сохранены.
        </Notice>
      )}

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="flex min-w-0 flex-col gap-5">
          <Card title="Ответы анкеты" subtitle="9 блоков модели Остервальдера. Нажмите «Изменить», чтобы выбрать другой ответ.">
            <ul className="flex flex-col divide-y divide-white/[0.06]">
              {QUESTIONS.map((q) => (
                <AnswerRow
                  key={q.key}
                  question={q}
                  value={answers[q.key] as AnswerValue}
                  answered={isAnswered(answers, q.key)}
                  changed={JSON.stringify(answers[q.key]) !== JSON.stringify(profile.answers[q.key])}
                  open={openBlock === q.key}
                  onOpen={() => setOpenBlock(q.key)}
                  onClose={() => setOpenBlock(null)}
                  onApply={(v) => {
                    setAnswers((a) => ({ ...a, [q.key]: v }));
                    setOpenBlock(null);
                    setCardStale(true);
                  }}
                />
              ))}
            </ul>
          </Card>

          <Card
            icon={<ScrollText className="size-[18px]" />}
            title="Карточка бизнеса"
            subtitle="До 800 знаков. Название компании в текст не включается."
            actions={<CardSourceBadge source={cardSource} />}
          >
            {cardStale && answersDirty && !regenerate.isPending && (
              <Notice
                tone="info"
                className="mb-4"
                title="Ответы изменены"
                action={
                  <Button size="sm" variant="secondary" onClick={() => regenerate.mutate()}>
                    Обновить
                  </Button>
                }
              >
                Карточка всё ещё описывает прежние ответы. Сформируйте её заново (ответы сохранятся новой версией) или поправьте вручную.
              </Notice>
            )}
            {regenerate.isError && (
              <Notice tone="danger" className="mb-4" title="Карточка не сформирована">
                {regenerate.error.message}
              </Notice>
            )}
            {regenerate.isPending ? (
              <div role="status" className="flex flex-col gap-2.5">
                <span className="sr-only">Формируем карточку…</span>
                <Skeleton className="h-4 w-full" />
                <Skeleton className="h-4 w-11/12" />
                <Skeleton className="h-4 w-8/12" />
              </div>
            ) : (
              <CardEditor
                text={cardText}
                editing={editingCard}
                onChange={(t) => {
                  setCardText(t);
                  setCardSource('user');
                }}
              />
            )}
            <div className="mt-4 flex flex-wrap gap-2">
              <Button
                variant="secondary"
                size="sm"
                icon={editingCard ? <Check className="size-4" /> : <PenLine className="size-4" />}
                onClick={() => setEditingCard((e) => !e)}
                disabled={regenerate.isPending}
              >
                {editingCard ? 'Готово' : 'Редактировать'}
              </Button>
              <Button variant="secondary" size="sm" icon={<RefreshCw className="size-4" />} loading={regenerate.isPending} onClick={() => regenerate.mutate()}>
                Сформировать заново
              </Button>
            </div>
          </Card>
        </div>

        <aside className="flex flex-col gap-5">
          <VersionsCard current={profile.version} />
          <Card as="div" title="Как работают версии">
            <ul className="flex list-disc flex-col gap-1.5 pl-4 text-body text-ink-2 marker:text-ink-3">
              <li>Каждое сохранение создаёт новую версию, старые не меняются. Ответы и карточка сохраняются отдельными версиями.</li>
              <li>Снимки колеса и отчёты диагностики ссылаются на версию, по которой посчитаны.</li>
              <li>Данные важнее анкеты: если они расходятся, колесо покажет оба источника.</li>
            </ul>
          </Card>
        </aside>
      </div>

      {dirty && (
        <div className="fixed inset-x-0 bottom-0 z-20 border-t border-line bg-sidebar/95 backdrop-blur-xl lg:left-[240px]">
          <div className="mx-auto flex max-w-[1280px] flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:px-6 lg:px-8">
            <p className="text-body text-ink-2 sm:mr-auto">
              Есть несохранённые изменения{answersDirty && cardDirty ? ': ответы и карточка' : answersDirty ? ': ответы' : ': карточка'}.
            </p>
            {save.isError && <p role="alert" className="text-body text-danger">{save.error.message}</p>}
            <div className="flex gap-2">
              <Button variant="secondary" icon={<RotateCcw className="size-4" />} onClick={reset} disabled={save.isPending} className="flex-1 sm:flex-none">
                Отменить
              </Button>
              <Button
                icon={<Save className="size-4" />}
                loading={save.isPending}
                disabled={over || !cardText.trim() || regenerate.isPending}
                onClick={() => save.mutate()}
                className="flex-1 sm:flex-none"
              >
                <span className="sm:hidden">Сохранить</span>
                <span className="hidden sm:inline">Сохранить новую версию</span>
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function AnswerRow({
  question,
  value,
  answered,
  changed,
  open,
  onOpen,
  onClose,
  onApply,
}: {
  question: Question;
  value: AnswerValue;
  answered: boolean;
  changed: boolean;
  open: boolean;
  onOpen: () => void;
  onClose: () => void;
  onApply: (v: string | string[] | null) => void;
}) {
  const [draft, setDraft] = useState<AnswerValue>(value);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) {
      setDraft(value);
      setError(null);
    }
  }, [open, value]);

  const skipped = answered && value === null;

  return (
    <li className="py-3.5 first:pt-0 last:pb-0">
      <div className="flex items-start gap-3">
        <span className="tnum mt-0.5 grid size-7 shrink-0 place-items-center rounded-full bg-cyan-soft text-[12px] font-bold text-cyan-bright">
          {question.step}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <p className="text-h3 font-semibold text-ink">{question.blockName}</p>
            {changed && <Badge tone="warning">Изменено</Badge>}
          </div>
          <p className="text-body text-ink-3">{question.title}</p>
          {!open && (
            <p className={cn('mt-1 text-[14px]', skipped || !answered ? 'text-ink-3 italic' : 'text-ink')}>
              {describeAnswer(question, value, answered)}
            </p>
          )}
        </div>
        {!open && (
          <Button variant="ghost" size="sm" icon={<PenLine className="size-4" />} onClick={onOpen} aria-label={`Изменить: ${question.blockName}`}>
            <span className="hidden sm:inline">Изменить</span>
          </Button>
        )}
      </div>

      {open && (
        <div className="mt-4 sm:pl-10">
          <QuestionOptions question={question} value={draft === null ? undefined : draft} onChange={(v) => { setDraft(v); setError(null); }} compact />
          {error && <p role="alert" className="mt-2 text-body text-danger">{error}</p>}
          <div className="mt-4 flex flex-wrap gap-2">
            <Button
              size="sm"
              icon={<Check className="size-4" />}
              onClick={() => {
                const err = validateAnswer(question, draft);
                if (draft === undefined || err) {
                  setError(err ?? 'Выберите вариант.');
                  return;
                }
                onApply(draft as string | string[] | null);
              }}
            >
              Применить
            </Button>
            <Button size="sm" variant="ghost" icon={<CircleHelp className="size-4" />} onClick={() => onApply(null)}>
              Затрудняюсь ответить
            </Button>
            <Button size="sm" variant="ghost" icon={<X className="size-4" />} onClick={onClose}>
              Отмена
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}

function VersionsCard({ current }: { current: number }) {
  const versions = useQuery({ queryKey: qk.versions, queryFn: () => api.profile.versions() });
  const [open, setOpen] = useState<number | null>(null);
  return (
    <Card as="div" icon={<History className="size-[18px]" />} title="Версии профиля">
      {versions.isPending ? (
        <div className="flex flex-col gap-2">
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
        </div>
      ) : versions.isError ? (
        <ErrorState title="Список версий недоступен" message={versions.error.message} onRetry={() => versions.refetch()} className="py-4" />
      ) : (
        <ol className="flex flex-col gap-2">
          {versions.data.map((v) => (
            <li
              key={v.version}
              className={cn(
                'rounded-[var(--radius-md)] border p-3',
                v.version === current ? 'border-line-accent bg-cyan-soft' : 'border-line bg-white/[0.02]',
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-[13px] font-semibold text-ink">Версия {v.version}</span>
                {v.version === current ? <Badge tone="accent">Текущая</Badge> : <span className="text-caption text-ink-3">Архив</span>}
              </div>
              <p className="mt-0.5 text-caption text-ink-3">{formatDateTime(v.updated_at)}</p>
              <p className="mt-0.5 text-caption text-ink-2">
                {v.is_complete ? 'Анкета завершена' : 'Анкета не завершена'} · карточка: {v.card_source === 'llm' ? 'подготовлена ИИ' : v.card_source === 'user' ? 'отредактирована вами' : 'шаблон'}
              </p>
              {v.version !== current && (
                <button type="button" onClick={() => setOpen(open === v.version ? null : v.version)} aria-expanded={open === v.version} className="mt-1 text-caption font-medium text-ink-accent hover:underline">
                  {open === v.version ? 'Скрыть' : 'Показать ответы и карточку'}
                </button>
              )}
              {open === v.version && <VersionDetails version={v.version} />}
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

/** GET /profile/versions/{version}: архивная версия только для просмотра. */
function VersionDetails({ version }: { version: number }) {
  const q = useQuery({ queryKey: qk.version(version), queryFn: () => api.profile.version(version) });
  if (q.isPending) return <Skeleton className="mt-2 h-16" />;
  if (q.isError) return <p className="mt-2 text-caption text-danger">{q.error.message}</p>;
  return (
    <div className="mt-2 flex flex-col gap-1.5 border-t border-line pt-2 text-caption text-ink-2">
      {QUESTIONS.map((qq) => (
        <p key={qq.key}>
          <span className="text-ink-3">{qq.blockName}:</span> {describeAnswer(qq, q.data.answers[qq.key], isAnswered(q.data.answers, qq.key))}
        </p>
      ))}
      {q.data.card_text && <p className="mt-1 rounded-[8px] bg-inset p-2 text-ink">{q.data.card_text}</p>}
    </div>
  );
}
