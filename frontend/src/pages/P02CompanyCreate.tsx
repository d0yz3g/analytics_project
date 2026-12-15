/**
 * P02. Создание компании (Ч2): название, отрасль, валюта.
 * Состояния: пустая форма, ошибка валидации, сохранение, успех → анкета.
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, Building2 } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { api, ApiRequestError, type Session } from '../api';
import { OnboardingLayout } from '../app/OnboardingLayout';
import { qk, useSession } from '../app/queries';
import { Button, Card, Notice } from '../design-system';
import { CompanyFields, fromCompany, toCompanyCreate, validateCompanyForm, type CompanyFormErrors, type CompanyFormValues } from './companyForm';

export function P02CompanyCreate() {
  const session = useSession();
  const [values, setValues] = useState<CompanyFormValues>(fromCompany(null));
  const [errors, setErrors] = useState<CompanyFormErrors>({});
  const qc = useQueryClient();
  const navigate = useNavigate();

  const create = useMutation({
    mutationFn: () => api.company.create(toCompanyCreate(values)),
    onSuccess: (company) => {
      qc.setQueryData<Session | null>(qk.session, (s) => (s ? { user: { ...s.user, has_company: true }, company } : s));
      navigate('/onboarding/questionnaire', { replace: true });
    },
    onError: (err) => {
      if (err instanceof ApiRequestError && err.field) setErrors({ [err.field]: err.message });
    },
  });

  if (session.data?.company) return <Navigate to="/onboarding/questionnaire" replace />;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const errs = validateCompanyForm(values, false);
    setErrors(errs);
    if (Object.keys(errs).length === 0) create.mutate();
  };

  const formError = create.error && !(create.error instanceof ApiRequestError && create.error.field) ? create.error.message : null;

  return (
    <OnboardingLayout stage={1}>
      <div className="mx-auto max-w-2xl">
        <h1 className="text-[22px] font-semibold sm:text-h1">Расскажите о компании</h1>
        <p className="mt-1 text-body-lg text-ink-2">Три поля — и перейдём к короткой анкете из девяти вопросов.</p>

        <Card className="mt-6" icon={<Building2 className="size-[18px]" />} title="Компания" subtitle="Эти данные можно изменить позже в настройках.">
          <form onSubmit={submit} noValidate className="flex flex-col gap-5">
            {formError && <Notice tone="danger" title="Не удалось сохранить">{formError}</Notice>}
            <CompanyFields
              values={values}
              errors={errors}
              withBalance={false}
              currencyHint="В этой валюте будут все суммы."
              onChange={(patch) => {
                setValues((v) => ({ ...v, ...patch }));
                setErrors((e) => {
                  const next = { ...e };
                  for (const k of Object.keys(patch)) delete next[k as keyof CompanyFormValues];
                  return next;
                });
              }}
            />
            <div className="flex flex-col-reverse gap-3 border-t border-line pt-5 sm:flex-row sm:justify-end">
              <Button type="submit" size="lg" loading={create.isPending} iconRight={<ArrowRight className="size-4" />} className="sm:min-w-56">
                Продолжить к анкете
              </Button>
            </div>
          </form>
        </Card>
      </div>
    </OnboardingLayout>
  );
}
