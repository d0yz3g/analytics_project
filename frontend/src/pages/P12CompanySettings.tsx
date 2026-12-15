/**
 * P12. Настройки компании (Ч2): название (до 80), отрасль (до 40), валюта, часовой пояс,
 * начальный остаток (PATCH /company, только изменённые поля). Валюта после загрузки данных
 * не меняется (решение автора, код currency_locked). Удаление аккаунта — DELETE /account.
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Building2, RotateCcw, Save, Trash2, TriangleAlert } from 'lucide-react';
import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, ApiRequestError, type Session } from '../api';
import { qk, useCoverage, useSession } from '../app/queries';
import { Button, Card, Field, Notice, PageHeader, TextInput } from '../design-system';
import { CompanyFields, fromCompany, toCompanyUpdate, validateCompanyForm, type CompanyFormErrors, type CompanyFormValues } from './companyForm';

export function P12CompanySettings() {
  const session = useSession();
  const coverage = useCoverage();
  const company = session.data?.company ?? null;
  const initial = useMemo(() => fromCompany(company), [company]);
  const [values, setValues] = useState<CompanyFormValues>(initial);
  const [errors, setErrors] = useState<CompanyFormErrors>({});
  const [saved, setSaved] = useState(false);
  const qc = useQueryClient();

  useEffect(() => setValues(initial), [initial]);

  const dirty = JSON.stringify(values) !== JSON.stringify(initial);
  const currencyLocked = !!(coverage.data?.sales || coverage.data?.money);

  const update = useMutation({
    mutationFn: () => api.company.update(toCompanyUpdate(values, initial)),
    onSuccess: (c) => {
      qc.setQueryData<Session | null>(qk.session, (s) => (s ? { ...s, company: c } : s));
      qc.invalidateQueries({ queryKey: qk.profile });
      qc.invalidateQueries({ queryKey: qk.coverage });
      qc.invalidateQueries({ queryKey: qk.indicators });
      setSaved(true);
    },
    onError: (err) => {
      if (err instanceof ApiRequestError && err.code === 'currency_locked') {
        setErrors({ currency: err.message });
        setValues((v) => ({ ...v, currency: initial.currency }));
      } else if (err instanceof ApiRequestError && err.field) setErrors({ [err.field]: err.message });
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const errs = validateCompanyForm(values, true);
    setErrors(errs);
    if (Object.keys(errs).length === 0) update.mutate();
  };

  const formError = update.error && !(update.error instanceof ApiRequestError && (update.error.field || update.error.code === 'currency_locked')) ? update.error.message : null;

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Настройки компании" subtitle="Основные параметры предприятия. Влияют на отображение сумм и расчёт остатка денег." />
      <Card icon={<Building2 className="size-[18px]" />} title="Параметры компании">
        <form onSubmit={submit} noValidate className="flex flex-col gap-5">
          {saved && !dirty && <Notice tone="success" title="Изменения сохранены" />}
          {formError && <Notice tone="danger" title="Не удалось сохранить">{formError}</Notice>}
          <CompanyFields
            values={values}
            errors={errors}
            withBalance
            currencyLocked={currencyLocked}
            onChange={(patch) => {
              setSaved(false);
              setValues((v) => ({ ...v, ...patch }));
              setErrors((e) => {
                const next = { ...e };
                for (const k of Object.keys(patch)) delete next[k as keyof CompanyFormValues];
                if ('opening_balance' in patch || 'opening_balance_date' in patch) {
                  delete next.opening_balance;
                  delete next.opening_balance_date;
                }
                return next;
              });
            }}
          />
          <div className="flex flex-col-reverse gap-3 border-t border-line pt-5 sm:flex-row sm:justify-end">
            <Button
              variant="secondary"
              icon={<RotateCcw className="size-4" />}
              disabled={!dirty || update.isPending}
              onClick={() => {
                setValues(initial);
                setErrors({});
              }}
            >
              Отменить изменения
            </Button>
            <Button type="submit" icon={<Save className="size-4" />} loading={update.isPending} disabled={!dirty}>
              Сохранить
            </Button>
          </div>
        </form>
      </Card>
      <DeleteAccount email={session.data?.user.email ?? ''} />
    </div>
  );
}

/** Удаление аккаунта с подтверждением вводом почты (без системных диалогов). */
function DeleteAccount({ email }: { email: string }) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState('');
  const navigate = useNavigate();
  const qc = useQueryClient();
  const del = useMutation({
    mutationFn: () => api.account.delete(),
    onSuccess: () => {
      qc.clear();
      navigate('/login', { replace: true });
    },
  });
  return (
    <Card className="mt-5" icon={<TriangleAlert className="size-[18px]" />} title="Удаление аккаунта" subtitle="Удаляются аккаунт, компания, профиль, загруженные данные и отчёты. Восстановить их нельзя.">
      {!open ? (
        <Button variant="secondary" icon={<Trash2 className="size-4" />} onClick={() => setOpen(true)}>
          Удалить аккаунт
        </Button>
      ) : (
        <div className="flex flex-col gap-3">
          <Field label={`Введите почту ${email}, чтобы подтвердить`}>
            {({ id }) => <TextInput id={id} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />}
          </Field>
          {del.isError && <Notice tone="danger" title="Аккаунт не удалён">{del.error.message}</Notice>}
          <div className="flex flex-wrap gap-2">
            <Button variant="danger" icon={<Trash2 className="size-4" />} disabled={typed.trim().toLowerCase() !== email.toLowerCase()} loading={del.isPending} onClick={() => del.mutate()}>
              Удалить навсегда
            </Button>
            <Button variant="ghost" onClick={() => { setOpen(false); setTyped(''); }}>
              Отмена
            </Button>
          </div>
        </div>
      )}
    </Card>
  );
}
