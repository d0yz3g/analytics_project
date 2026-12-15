/**
 * P08. История загрузок (Ч2): GET /uploads (UploadReport, новые сверху). Файл, период, загружено,
 * отброшено, точные дубли (exact_duplicate_rows), статус; подробности — итог, замечания уровня файла
 * отдельно от построчных. Удаление — DELETE /uploads/{id} с подтверждением (данные пересчитываются).
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Banknote, ChevronDown, CloudUpload, FileQuestion, History, ShoppingCart, Trash2, XCircle } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { DATA_DEPENDENT, useUploads } from '../app/queries';
import type { UploadReport } from '../contracts/generated';
import { FILE_LEVEL_CODES } from '../contracts/labels';
import { Badge, Button, Card, EmptyState, ErrorState, Notice, PageHeader, Skeleton, cn } from '../design-system';
import { formatDateTime, formatInt, formatPeriod } from '../lib/format';

const STATUS: Record<UploadReport['status'], { label: string; tone: 'positive' | 'warning' | 'danger' | 'neutral' }> = {
  done: { label: 'Готово', tone: 'positive' },
  processing: { label: 'Обрабатывается', tone: 'warning' },
  failed: { label: 'Не загружен', tone: 'danger' },
  needs_mapping: { label: 'Нужно сопоставление', tone: 'neutral' },
};

const KIND_LABEL = (k: UploadReport['kind']) => (k === 'sales' ? 'Продажи' : k === 'money' ? 'Движение денег' : 'Тип не определён');

export function P08Uploads() {
  const uploads = useUploads();
  const [open, setOpen] = useState<string | null>(null);

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader
        title="История загрузок"
        subtitle="Все импорты файлов. Исходные файлы не хранятся — только проверенные строки и сведения о загрузке."
        actions={
          <Link to="/import">
            <Button size="sm" icon={<CloudUpload className="size-4" />}>Загрузить данные</Button>
          </Link>
        }
      />
      <Card padded={false}>
        {uploads.isPending ? (
          <div className="flex flex-col gap-2 p-4 sm:p-6">
            {[0, 1, 2].map((i) => <Skeleton key={i} className="h-14" />)}
          </div>
        ) : uploads.isError ? (
          <ErrorState message={uploads.error.message} onRetry={() => uploads.refetch()} />
        ) : uploads.data.length === 0 ? (
          <EmptyState
            icon={History}
            title="Загрузок пока нет"
            message="Загрузите продажи или движение денег, чтобы появились показатели и полное колесо баланса."
            action={<Link to="/import"><Button icon={<CloudUpload className="size-4" />}>Загрузить первый файл</Button></Link>}
          />
        ) : (
          <>
            <div className="hidden grid-cols-[minmax(0,2fr)_minmax(0,1fr)_96px_96px_96px_140px_32px] gap-3 border-b border-line px-6 py-3 text-caption font-medium text-ink-3 lg:grid">
              <span>Файл</span>
              <span>Период</span>
              <span className="text-right">Загружено</span>
              <span className="text-right">Отброшено</span>
              <span className="text-right">Точные дубли</span>
              <span>Статус</span>
              <span />
            </div>
            <ul>
              {uploads.data.map((u) => {
                const id = u.upload_id ?? u.filename;
                return <UploadRow key={id} u={u} open={open === id} onToggle={() => setOpen(open === id ? null : id)} />;
              })}
            </ul>
          </>
        )}
      </Card>
    </div>
  );
}

function UploadRow({ u, open, onToggle }: { u: UploadReport; open: boolean; onToggle: () => void }) {
  const Icon = u.kind === 'sales' ? ShoppingCart : u.kind === 'money' ? Banknote : FileQuestion;
  const st = STATUS[u.status];
  const detailsId = `upload-${u.upload_id}`;
  const dup = u.exact_duplicate_rows ?? 0;
  return (
    <li className="border-b border-line last:border-b-0">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        aria-controls={detailsId}
        className="grid w-full grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-1.5 px-4 py-3.5 text-left hover:bg-white/[0.03] sm:px-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_96px_96px_96px_140px_32px] lg:items-center"
      >
        <span className="flex min-w-0 items-center gap-3">
          <span className={cn('grid size-9 shrink-0 place-items-center rounded-[8px]', u.status === 'failed' ? 'bg-danger-soft text-danger' : 'bg-cyan-soft text-cyan-bright')} aria-hidden><Icon className="size-4" /></span>
          <span className="min-w-0">
            <span className="block truncate font-semibold text-ink">{u.filename}</span>
            <span className="block text-caption text-ink-3">{KIND_LABEL(u.kind)} · {formatDateTime(u.created_at)}</span>
          </span>
        </span>
        <span className="justify-self-end lg:order-6 lg:justify-self-start"><Badge tone={st.tone}>{st.label}</Badge></span>
        <span className="col-span-2 text-body text-ink-2 lg:order-2 lg:col-span-1">
          {u.period_from ? (u.period_from === u.period_to ? formatPeriod(u.period_from) : `${formatPeriod(u.period_from, 'short')} — ${formatPeriod(u.period_to, 'short')}`) : '—'}
        </span>
        <span className="tnum col-span-2 flex flex-wrap gap-x-4 text-body lg:contents">
          <span className="text-positive lg:order-3 lg:text-right"><span className="text-ink-3 lg:hidden">Загружено </span>{formatInt(u.rows_loaded)}</span>
          <span className={cn('lg:order-4 lg:text-right', u.rows_dropped ? 'text-danger' : 'text-ink-3')}><span className="text-ink-3 lg:hidden">Отброшено </span>{formatInt(u.rows_dropped)}</span>
          <span className={cn('lg:order-5 lg:text-right', dup ? 'text-warning' : 'text-ink-3')}><span className="text-ink-3 lg:hidden">Точные дубли </span>{formatInt(dup)}</span>
        </span>
        <ChevronDown className={cn('hidden size-4 text-ink-3 transition-transform lg:order-7 lg:block', open && 'rotate-180')} aria-hidden />
      </button>
      {open && <UploadDetails u={u} id={detailsId} />}
    </li>
  );
}

function UploadDetails({ u, id }: { u: UploadReport; id: string }) {
  const [confirm, setConfirm] = useState(false);
  const qc = useQueryClient();
  const del = useMutation({
    mutationFn: () => api.uploads.delete(u.upload_id!),
    onSuccess: () => {
      for (const k of DATA_DEPENDENT) qc.invalidateQueries({ queryKey: [k] });
    },
  });
  const fileIssues = u.issues.filter((i) => i.column === null && FILE_LEVEL_CODES.has(i.code));
  const rowIssues = u.issues.filter((i) => !fileIssues.includes(i));
  return (
    <div id={id} className="border-t border-line bg-white/[0.02] px-4 py-4 sm:px-6">
      {(u.summary_ru || u.error_message_ru) && <p className={cn('mb-3 text-body', u.error_message_ru ? 'text-danger' : 'text-ink')}>{u.error_message_ru ?? u.summary_ru}</p>}
      <dl className="grid gap-x-6 gap-y-2 text-body sm:grid-cols-3">
        <div><dt className="text-caption text-ink-3">Строк в файле</dt><dd className="tnum text-ink">{formatInt(u.rows_total)}</dd></div>
        <div><dt className="text-caption text-ink-3">Завершено</dt><dd className="text-ink">{u.finished_at ? formatDateTime(u.finished_at) : '—'}</dd></div>
        <div><dt className="text-caption text-ink-3">Идентификатор</dt><dd className="truncate font-mono text-caption text-ink-2">{u.upload_id ?? '—'}</dd></div>
      </dl>

      <p className="mt-4 mb-1.5 text-caption font-semibold text-ink-2">О файле в целом</p>
      {fileIssues.length === 0 ? (
        <p className="text-body text-ink-3">Замечаний уровня файла нет.</p>
      ) : (
        <ul className="flex flex-col gap-1 text-body">
          {fileIssues.map((i) => (
            <li key={i.code} className="flex items-start gap-1.5 text-ink-2">
              {i.severity === 'error' ? <XCircle className="mt-0.5 size-3.5 shrink-0 text-danger" aria-hidden /> : <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warning" aria-hidden />}
              {i.message_ru}
            </li>
          ))}
        </ul>
      )}
      <p className="mt-3 mb-1.5 text-caption font-semibold text-ink-2">По строкам</p>
      {rowIssues.length === 0 ? (
        <p className="text-body text-ink-3">{u.rows_dropped ? 'Подробности по отброшенным строкам не сохранены для этой загрузки.' : 'Замечаний нет.'}</p>
      ) : (
        <ul className="flex flex-col gap-1 text-body">
          {rowIssues.map((i, k) => (
            <li key={k} className="text-ink-2">
              <Badge tone={i.severity === 'error' ? 'danger' : i.severity === 'warning' ? 'warning' : 'info'} className="mr-1.5">{formatInt(i.count)}</Badge>
              {i.message_ru}
              {i.column && <span className="text-ink-3"> · столбец «{i.column}»</span>}
              {i.example_rows.length > 0 && <span className="tnum text-ink-3"> · строки {i.example_rows.map((r) => formatInt(r)).join(', ')}</span>}
            </li>
          ))}
        </ul>
      )}

      {u.upload_id && u.status !== 'processing' && (
        <div className="mt-4 border-t border-line pt-3">
          {del.isError && <Notice tone="danger" className="mb-3" title="Загрузка не удалена">{del.error.message}</Notice>}
          {!confirm ? (
            <Button variant="ghost" size="sm" icon={<Trash2 className="size-4" />} onClick={() => setConfirm(true)}>
              Удалить загрузку
            </Button>
          ) : (
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <p className="text-body text-ink-2">{u.status === 'done' ? 'Строки этой загрузки удалятся, показатели и колесо пересчитаются.' : 'Запись о неудачной загрузке удалится.'}</p>
              <div className="flex gap-2">
                <Button variant="danger" size="sm" loading={del.isPending} icon={<Trash2 className="size-4" />} onClick={() => del.mutate()}>Удалить</Button>
                <Button variant="ghost" size="sm" onClick={() => setConfirm(false)}>Отмена</Button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
