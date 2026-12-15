/**
 * P04. Карточка бизнеса (Ч2): текст до 800 знаков по ответам анкеты.
 * POST /profile/card/generate → CardProposal (llm или template — шаблон при недоступности модели, не ошибка).
 * Подтверждение — PUT /profile/card (R13: завершённая версия неизменяема, появляется новая) → предварительное колесо (P09).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, ArrowRight, Check, PenLine, RefreshCw, ScrollText } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { api } from '../api';
import { OnboardingLayout } from '../app/OnboardingLayout';
import { qk, useProfile } from '../app/queries';
import { profileReady } from '../app/guards';
import { CARD_MAX_LENGTH, type ProfileAnswers } from '../contracts/questionnaire';
import type { BusinessProfile } from '../contracts/generated';

type CardSource = BusinessProfile['card_source'];
import { Button, Card, ErrorState, LoadingState, Notice, Skeleton } from '../design-system';
import { AnswersSummary } from './AnswersSummary';
import { CardEditor, CardSourceBadge } from './CardEditor';

export function P04BusinessCard() {
  const profile = useProfile();
  const [confirmed, setConfirmed] = useState(false);

  // Порядок важен: после подтверждения профиль готов, но вести нужно на колесо, а не в P13.
  if (confirmed) return <Navigate to="/wheel" replace state={{ fromOnboarding: true }} />;
  if (profileReady(profile.data)) return <Navigate to="/settings/profile" replace />;

  let body;
  if (profile.isPending) body = <LoadingState label="Загружаем ответы…" />;
  else if (profile.isError)
    body = (
      <Card>
        <ErrorState message={profile.error.message} onRetry={() => profile.refetch()} />
      </Card>
    );
  else if (!profile.data?.is_complete) return <Navigate to="/onboarding/questionnaire" replace />;
  else body = <CardStep answers={profile.data.answers} version={profile.data.version} onConfirmed={() => setConfirmed(true)} />;

  return <OnboardingLayout stage={3}>{body}</OnboardingLayout>;
}

function CardStep({ answers, version, onConfirmed }: { answers: ProfileAnswers; version: number; onConfirmed: () => void }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const gen = useQuery({
    queryKey: ['card-generate', version],
    queryFn: () => api.profile.generateCard(),
    staleTime: Infinity,
    retry: false,
  });

  const [text, setText] = useState('');
  const [source, setSource] = useState<CardSource>('template');
  const [editing, setEditing] = useState(false);
  const [touched, setTouched] = useState(false);

  useEffect(() => {
    if (gen.data) {
      setText(gen.data.card_text);
      setSource(gen.data.card_source);
      setTouched(false);
    }
  }, [gen.data]);

  const confirm = useMutation({
    mutationFn: () => api.profile.putCard({ card_text: text.trim(), card_source: touched ? 'user' : source }),
    onSuccess: (p) => {
      onConfirmed();
      qc.setQueryData(qk.profile, p);
      qc.invalidateQueries({ queryKey: qk.versions });
    },
  });

  const over = text.length > CARD_MAX_LENGTH;
  const empty = text.trim().length === 0;
  const generating = gen.isFetching;

  return (
    <div className="mx-auto max-w-4xl">
      <h1 className="text-[22px] font-semibold sm:text-h1">Карточка бизнеса</h1>
      <p className="mt-1 max-w-2xl text-body-lg text-ink-2">
        Короткое описание по вашим ответам. Проверьте, что всё верно: по нему система подбирает разрезы и гипотезы.
      </p>

      <Card
        className="mt-6"
        icon={<ScrollText className="size-[18px]" />}
        title="Описание бизнеса"
        subtitle="Не длиннее 800 знаков. Название компании в текст не включается."
        actions={!generating && gen.data && <CardSourceBadge source={touched ? 'user' : source} />}
      >
        {generating ? (
          <div role="status" aria-live="polite" className="flex flex-col gap-2.5">
            <span className="sr-only">Формируем карточку…</span>
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-11/12" />
            <Skeleton className="h-4 w-10/12" />
            <Skeleton className="h-4 w-7/12" />
            <p className="mt-2 text-body text-ink-3">Формируем карточку по ответам анкеты…</p>
          </div>
        ) : gen.isError ? (
          <ErrorState
            title="Не удалось сформировать карточку"
            message={gen.error.message}
            onRetry={() => gen.refetch()}
          />
        ) : (
          <>
            {gen.data?.card_source === 'template' && !touched && (
              <Notice tone="info" className="mb-4" title="Карточка собрана по шаблону">
                Текст составлен из ваших ответов без языковой модели (например, если она сейчас недоступна). Его можно отредактировать или сформировать заново позже.
              </Notice>
            )}
            <CardEditor
              text={text}
              editing={editing}
              onChange={(t) => {
                setText(t);
                setTouched(true);
              }}
            />
            <div className="mt-4 flex flex-wrap gap-2">
              <Button
                variant="secondary"
                size="sm"
                icon={editing ? <Check className="size-4" /> : <PenLine className="size-4" />}
                onClick={() => setEditing((e) => !e)}
              >
                {editing ? 'Готово' : 'Редактировать'}
              </Button>
              <Button variant="secondary" size="sm" icon={<RefreshCw className="size-4" />} onClick={() => gen.refetch()}>
                Сформировать заново
              </Button>
            </div>
          </>
        )}
      </Card>

      <Card className="mt-5" title="Ваши ответы" subtitle="Чтобы изменить ответ, вернитесь к нужному шагу анкеты.">
        <AnswersSummary answers={answers} onEdit={(step) => navigate(`/onboarding/questionnaire?step=${step}`)} />
      </Card>

      {confirm.isError && (
        <Notice tone="danger" className="mt-5" title="Профиль не сохранён">
          {confirm.error.message}
        </Notice>
      )}

      <div className="mt-6 flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between">
        <Button variant="secondary" icon={<ArrowLeft className="size-4" />} onClick={() => navigate('/onboarding/questionnaire?step=9')}>
          Вернуться к анкете
        </Button>
        <Button
          size="lg"
          iconRight={<ArrowRight className="size-4" />}
          loading={confirm.isPending}
          disabled={generating || gen.isError || over || empty}
          onClick={() => confirm.mutate()}
        >
          Подтвердить и перейти к колесу
        </Button>
      </div>
    </div>
  );
}
