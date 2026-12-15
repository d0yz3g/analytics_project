/**
 * P03. Анкета «Профиль бизнеса»: 9 шагов, по одному вопросу на блок Остервальдера (Ч2).
 * Правила: только варианты из контракта; ограничения выбора; «Затрудняюсь ответить» = null;
 * анкету можно прервать и продолжить: каждый ответ уходит в PUT /profile/answers, незавершённая
 * версия профиля правится на месте (R13), отдельного черновика нет.
 * Из макета убраны поля свободного текста: в контракте их нет.
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, ArrowRight, CircleHelp, LogOut, Sparkles } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { api } from '../api';
import { OnboardingLayout } from '../app/OnboardingLayout';
import { qk, useProfile } from '../app/queries';
import { profileReady } from '../app/guards';
import {
  QUESTIONS,
  countAnswered,
  firstUnansweredStep,
  isAnswered,
  validateAnswer,
  type ProfileAnswers,
} from '../contracts/questionnaire';
import { Badge, Button, Card, ErrorState, LoadingState, Notice, ProgressBar, StepDots, type StepState } from '../design-system';
import { pluralRu } from '../lib/format';
import { QuestionOptions, type AnswerValue } from './QuestionOptions';

export function P03Questionnaire() {
  const profile = useProfile();
  const [params] = useSearchParams();
  const p = profile.data;
  // Завершённая анкета: в первичной настройке к шагу можно вернуться с карточки (?step=);
  // после подтверждения карточки анкета правится в P13.
  if (p && profileReady(p)) return <Navigate to="/settings/profile" replace />;
  if (p && p.is_complete && !params.get('step')) return <Navigate to="/onboarding/card" replace />;

  return (
    <OnboardingLayout stage={2} aside={<SaveAndExit />}>
      {profile.isPending ? (
        <LoadingState label="Загружаем анкету…" />
      ) : profile.isError ? (
        <Card>
          <ErrorState message={profile.error.message} onRetry={() => profile.refetch()} />
        </Card>
      ) : (
        <Wizard initial={p?.answers ?? {}} />
      )}
    </OnboardingLayout>
  );
}

function SaveAndExit() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const out = useMutation({
    mutationFn: () => api.auth.logout(),
    onSuccess: () => {
      qc.clear();
      navigate('/login', { replace: true });
    },
  });
  return (
    <Button variant="ghost" size="sm" icon={<LogOut className="size-4" />} loading={out.isPending} onClick={() => out.mutate()}>
      <span className="hidden sm:inline">Продолжить позже</span>
      <span className="sm:hidden">Выйти</span>
    </Button>
  );
}

function Wizard({ initial }: { initial: ProfileAnswers }) {
  const [answers, setAnswers] = useState<ProfileAnswers>(initial);
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();

  const requested = Number(params.get('step'));
  const fallbackStep = firstUnansweredStep(answers) ?? 9;
  const step = Number.isInteger(requested) && requested >= 1 && requested <= 9 ? requested : fallbackStep;
  const question = QUESTIONS[step - 1];

  const [value, setValue] = useState<AnswerValue>(() => answers[question.key] as AnswerValue);
  const [error, setError] = useState<string | null>(null);

  // При смене шага подставляем сохранённый ответ.
  useEffect(() => {
    setValue(answers[question.key] as AnswerValue);
    setError(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [question.key]);

  const goTo = (n: number) => setParams({ step: String(n) }, { replace: false });

  const save = useMutation({
    mutationFn: (next: ProfileAnswers) => api.profile.putAnswers({ answers: next }),
    onSuccess: (p, next) => {
      qc.setQueryData(qk.profile, p);
      setAnswers(next);
      const nextStep = step < 9 ? step + 1 : null;
      if (nextStep) goTo(nextStep);
      else {
        const missing = firstUnansweredStep(next);
        if (missing) goTo(missing);
        else navigate('/onboarding/card');
      }
    },
  });

  const commit = (v: AnswerValue) => {
    if (v !== null) {
      const err = validateAnswer(question, v);
      if (err) {
        setError(err);
        return;
      }
    }
    setError(null);
    save.mutate({ ...answers, [question.key]: v ?? null });
  };

  const states: StepState[] = useMemo(
    () =>
      QUESTIONS.map((q) => {
        if (q.step === step) return 'current';
        if (!isAnswered(answers, q.key)) return 'todo';
        return answers[q.key] === null ? 'skipped' : 'done';
      }),
    [answers, step],
  );

  const answered = countAnswered(answers);
  const left = 9 - answered;
  const isSkipped = value === null && isAnswered(answers, question.key);

  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="label-caps text-cyan-bright">
            Шаг {step} из 9 · {question.blockName}
          </p>
        </div>
        <p className="tnum text-body text-ink-2">
          {answered === 9 ? 'Все вопросы отвечены' : `Осталось ${left} ${pluralRu(left, 'вопрос', 'вопроса', 'вопросов')}`}
        </p>
      </div>
      <ProgressBar value={answered} max={9} label="Заполнено вопросов" className="mb-3" />
      <StepDots states={states} labels={QUESTIONS.map((q) => q.blockName)} onSelect={(i) => goTo(i + 1)} />

      <Card className="mt-6" as="div">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            commit(value);
          }}
        >
          <fieldset>
            <legend className="text-[20px] leading-snug font-semibold text-ink sm:text-[22px]">{question.title}</legend>
            <p className="mt-1.5 mb-5 text-body-lg text-ink-2">
              {question.description}
              {question.kind === 'single' ? ' Один вариант.' : ''}
            </p>

            {isSkipped && (
              <Notice tone="info" className="mb-4" title="Сейчас отмечено «Затрудняюсь ответить»">
                Можно выбрать вариант и нажать «Далее», чтобы заменить ответ.
              </Notice>
            )}

            <QuestionOptions
              question={question}
              value={value === null ? undefined : value}
              onChange={(v) => {
                setValue(v);
                setError(null);
              }}
            />
          </fieldset>

          {error && (
            <p role="alert" className="mt-3 text-body text-danger">
              {error}
            </p>
          )}
          {save.isError && (
            <Notice tone="danger" className="mt-4" title="Ответ не сохранён">
              {save.error.message} Выбор на экране сохранится, нажмите кнопку ещё раз.
            </Notice>
          )}

          <div className="mt-6 flex flex-col gap-3 border-t border-line pt-5 sm:flex-row sm:items-center">
            <Button
              variant="secondary"
              icon={<ArrowLeft className="size-4" />}
              disabled={step === 1 || save.isPending}
              onClick={() => goTo(step - 1)}
              className="order-3 sm:order-1"
            >
              Назад
            </Button>
            <Button
              variant="ghost"
              icon={<CircleHelp className="size-4" />}
              disabled={save.isPending}
              onClick={() => {
                setValue(null);
                commit(null);
              }}
              className="order-2 sm:ml-auto"
            >
              Затрудняюсь ответить
            </Button>
            <Button
              type="submit"
              loading={save.isPending}
              iconRight={step === 9 ? <Sparkles className="size-4" /> : <ArrowRight className="size-4" />}
              className="order-1 sm:order-3 sm:min-w-44"
            >
              {step === 9 ? 'Сформировать карточку' : 'Далее'}
            </Button>
          </div>
        </form>
      </Card>

      <p className="mt-4 flex flex-wrap items-center gap-2 text-caption text-ink-3">
        <Badge tone="positive">Ответ сохраняется на каждом шаге</Badge>
        Анкету можно прервать и вернуться к ней позже.
      </p>
    </div>
  );
}
