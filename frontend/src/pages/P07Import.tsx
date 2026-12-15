/**
 * P07. Загрузка данных (Ч2), по разделу 11 паспорта:
 * P07.1 тип и файл → POST /uploads/preview (UploadPreview) → P07.2 просмотр (лист, строка заголовка)
 * → P07.3 сопоставление столбцов (ColumnMapping v1.2.3, R21) → POST /uploads (202 processing или 200 needs_mapping)
 * → P07.4 обработка: опрос GET /uploads/{id} → P07.5 результат: коды уровня файла отдельно от построчных,
 * точные дубли (exact_duplicate_rows), статьи без класса (PUT /category-map).
 * Исходный файл не сохраняется: он уходит на сервер дважды (предпросмотр и загрузка) и обрабатывается в памяти.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Banknote,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  FileWarning,
  Loader2,
  RefreshCw,
  ShieldCheck,
  ShoppingCart,
  UploadCloud,
  X,
  XCircle,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState, type DragEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api';
import { DATA_DEPENDENT, qk } from '../app/queries';
import type { CategoryMapEntry, ColumnMapping, CostClass, UploadKind, UploadPreview, UploadReport } from '../contracts/generated';
import { COST_CLASS_IN, COST_CLASS_LABELS, COST_CLASS_OUT, FILE_LEVEL_CODES } from '../contracts/labels';
import { validate } from '../contracts/validate';
import { Badge, Button, Card, Field, Notice, PageHeader, Segmented, Select, TextInput, cn } from '../design-system';
import { formatInt, formatNumber, formatPeriod, pluralRu } from '../lib/format';

type Stage = 1 | 2 | 3 | 4 | 5;
const STAGES = ['Тип и файл', 'Просмотр', 'Столбцы', 'Обработка', 'Результат'];

type MappingFields = ColumnMapping['mapping'];
type FieldKey = keyof MappingFields;
type DirectionWay = 'column' | 'columns' | 'sign';

const KINDS: { id: UploadKind; title: string; text: string; icon: typeof ShoppingCart; contract: string }[] = [
  { id: 'sales', title: 'Продажи', text: 'Дата, товар, сумма или цена; если есть — количество, клиент, канал, себестоимость, номер чека.', icon: ShoppingCart, contract: 'SaleRow' },
  { id: 'money', title: 'Движение денег', text: 'Дата и сумма с направлением: столбец «Приход/Расход», два столбца или знак суммы; если есть — статья, контрагент.', icon: Banknote, contract: 'MoneyRow' },
];

interface FieldSpec {
  field: FieldKey;
  label: string;
  hint: string;
}

/** Поля сопоставления (R21). Обязательность показывается по виду данных и выбранному способу. */
const SALES_FIELDS: FieldSpec[] = [
  { field: 'date', label: 'Дата', hint: 'ГГГГ-ММ-ДД или ДД.ММ.ГГГГ' },
  { field: 'product', label: 'Товар или услуга', hint: 'Название позиции' },
  { field: 'quantity', label: 'Количество', hint: 'Если нет — в каждой строке 1; возврат — отрицательное' },
  { field: 'customer', label: 'Клиент', hint: 'Для показателей по клиентам' },
  { field: 'channel', label: 'Канал', hint: 'Магазин, сайт, маркетплейс…' },
  { field: 'unit_cost', label: 'Себестоимость единицы', hint: 'Для валовой прибыли' },
  { field: 'order_id', label: 'Номер чека или заказа', hint: 'Для числа продаж и среднего чека' },
  { field: 'currency', label: 'Валюта', hint: 'Только для проверки: совпадает ли с валютой компании' },
];
const MONEY_FIELDS: FieldSpec[] = [
  { field: 'date', label: 'Дата', hint: 'ГГГГ-ММ-ДД или ДД.ММ.ГГГГ' },
  { field: 'category', label: 'Статья', hint: 'Если нет — статья по умолчанию' },
  { field: 'counterparty', label: 'Контрагент', hint: 'Для доли крупнейшего поставщика' },
  { field: 'currency', label: 'Валюта', hint: 'Только для проверки: совпадает ли с валютой компании' },
];

export interface MappingState {
  fields: Partial<Record<FieldKey, string>>;
  /** Продажи: сумма строки или цена за единицу. */
  amountFrom: 'amount' | 'unit_price';
  /** Деньги: способ направления (R21). */
  way: DirectionWay;
  /** Значение столбца направления → in / out / '' (не учитывать). */
  dirValues: Record<string, 'in' | 'out' | ''>;
  dateFormat: string;
  decimal: '' | '.' | ',';
}

const IN_WORDS = /приход|поступ|доход|^in$|зачисл|кредит/i;
const OUT_WORDS = /расход|списан|оплат|^out$|выплат|дебет/i;

export function stateFromSuggestion(kind: UploadKind, s: ColumnMapping | null): MappingState {
  const fields = { ...(s?.mapping ?? {}) } as MappingState['fields'];
  const way: DirectionWay = fields.amount_in || fields.amount_out ? 'columns' : s?.direction_from_sign ? 'sign' : 'column';
  return {
    fields,
    amountFrom: kind === 'sales' && !fields.amount && fields.unit_price ? 'unit_price' : 'amount',
    way,
    dirValues: {},
    dateFormat: s?.date_format ?? '',
    decimal: s?.decimal_separator ?? '',
  };
}

/** Собрать ColumnMapping v1.2.3 из состояния формы (ровно один способ направления, одна сумма). */
export function buildMapping(kind: UploadKind, st: MappingState, preview: Pick<UploadPreview, 'sheet'>, headerRow?: number): ColumnMapping {
  const keep = (keys: FieldKey[]) => Object.fromEntries(keys.filter((k) => st.fields[k]).map((k) => [k, st.fields[k]!])) as MappingFields;
  const base: Omit<ColumnMapping, 'mapping'> = {
    kind,
    ...(preview.sheet ? { sheet: preview.sheet } : {}),
    ...(headerRow ? { header_row: headerRow } : {}),
    ...(st.dateFormat ? { date_format: st.dateFormat } : {}),
    ...(st.decimal ? { decimal_separator: st.decimal } : {}),
  };
  if (kind === 'sales') {
    return { ...base, mapping: keep(['date', 'product', st.amountFrom, 'quantity', 'customer', 'channel', 'unit_cost', 'order_id', 'currency']) };
  }
  if (st.way === 'columns') return { ...base, mapping: keep(['date', 'amount_in', 'amount_out', 'category', 'counterparty', 'currency']) };
  if (st.way === 'sign') return { ...base, mapping: keep(['date', 'amount', 'category', 'counterparty', 'currency']), direction_from_sign: true };
  const entries = Object.entries(st.dirValues);
  return {
    ...base,
    mapping: keep(['date', 'amount', 'direction', 'category', 'counterparty', 'currency']),
    direction_values: { in: entries.filter(([, v]) => v === 'in').map(([k]) => k), out: entries.filter(([, v]) => v === 'out').map(([k]) => k) } as ColumnMapping['direction_values'] & object,
  };
}

/** Что ещё нужно для отправки: подсказки владельцу (обязательные поля, один столбец — одно поле, схема). */
export function mappingProblems(cm: ColumnMapping): string[] {
  const m = cm.mapping as Record<string, string>;
  const out: string[] = [];
  if (!m.date) out.push('выберите столбец с датой');
  if (cm.kind === 'sales') {
    if (!m.product) out.push('выберите столбец с товаром');
    if (!m.amount && !m.unit_price) out.push('выберите столбец с суммой или ценой');
  } else if (cm.direction_from_sign) {
    if (!m.amount) out.push('выберите столбец с суммой');
  } else if (cm.direction_values === undefined) {
    // Два столбца «Приход/Расход».
    if (!m.amount_in || !m.amount_out) out.push('выберите оба столбца «Приход» и «Расход»');
  } else {
    if (!m.amount) out.push('выберите столбец с суммой');
    if (!m.direction) out.push('выберите столбец направления');
    else if (!cm.direction_values?.in.length || !cm.direction_values?.out.length) out.push('отметьте, какие значения означают приход и какие расход');
  }
  const cols = Object.values(m);
  if (new Set(cols).size !== cols.length) out.push('один столбец выбран для нескольких полей');
  if (!out.length) {
    const errs = validate('column_mapping.schema.json', cm);
    if (errs.length) out.push('сопоставление не проходит контракт ColumnMapping');
  }
  return out;
}

export function P07Import() {
  const [stage, setStage] = useState<Stage>(1);
  const [kind, setKind] = useState<UploadKind>('sales');
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<UploadPreview | null>(null);
  const [headerRow, setHeaderRow] = useState<number | undefined>(undefined);
  const [mstate, setMstate] = useState<MappingState>(stateFromSuggestion('sales', null));
  const [needsMapping, setNeedsMapping] = useState<string | null>(null);
  const [uploadId, setUploadId] = useState<string | null>(null);
  const [result, setResult] = useState<UploadReport | null>(null);
  const qc = useQueryClient();

  const loadPreview = useMutation({
    mutationFn: (opts: { sheet?: string; header_row?: number }) => api.uploads.preview(file as File, { kind, ...opts }),
    onSuccess: (p) => {
      setPreview(p);
      setMstate(stateFromSuggestion(kind, p.suggested_mapping));
      setStage((s) => (s === 1 ? 2 : s));
    },
  });

  const upload = useMutation({
    mutationFn: () => api.uploads.create(file as File, buildMapping(kind, mstate, preview!, headerRow)),
    onSuccess: (r) => {
      if (r.status === 'needs_mapping') {
        // R9: запись не создана, сервер просит подтвердить сопоставление.
        setNeedsMapping(r.error_message_ru ?? 'Сервер не смог применить сопоставление. Проверьте столбцы.');
        if (r.column_mapping) setMstate(stateFromSuggestion(kind, r.column_mapping));
        setStage(3);
        return;
      }
      setUploadId(r.upload_id);
      setStage(4);
    },
  });

  const restart = () => {
    setStage(1);
    setFile(null);
    setPreview(null);
    setHeaderRow(undefined);
    setResult(null);
    setUploadId(null);
    setNeedsMapping(null);
    loadPreview.reset();
    upload.reset();
  };

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader
        title="Загрузка данных"
        subtitle="Excel (.xlsx) или CSV. Повторные загрузки пополняют данные: строки, которые уже есть в базе, не задваиваются."
        actions={
          <Link to="/uploads">
            <Button variant="secondary" size="sm">История загрузок</Button>
          </Link>
        }
      />
      <ImportStepper stage={stage} />

      {stage === 1 && (
        <StageSelect
          kind={kind}
          setKind={(k) => {
            setKind(k);
            loadPreview.reset();
          }}
          file={file}
          setFile={(f) => {
            setFile(f);
            loadPreview.reset();
          }}
          loading={loadPreview.isPending}
          error={loadPreview.error}
          onNext={() => loadPreview.mutate({})}
        />
      )}
      {stage === 2 && preview && file && (
        <StagePreview
          preview={preview}
          filename={file.name}
          headerRow={headerRow}
          loading={loadPreview.isPending}
          error={loadPreview.error}
          onReload={(opts) => {
            setHeaderRow(opts.header_row);
            loadPreview.mutate(opts);
          }}
          onBack={restart}
          onNext={() => setStage(3)}
        />
      )}
      {stage === 3 && preview && (
        <StageMapping
          kind={kind}
          preview={preview}
          state={mstate}
          setState={(s) => {
            setMstate(s);
            upload.reset();
          }}
          headerRow={headerRow}
          serverNote={needsMapping}
          loading={upload.isPending}
          error={upload.error}
          onBack={() => setStage(2)}
          onNext={() => {
            setNeedsMapping(null);
            upload.mutate();
          }}
        />
      )}
      {stage === 4 && uploadId && (
        <StageProcessing
          uploadId={uploadId}
          onDone={(r) => {
            setResult(r);
            for (const k of DATA_DEPENDENT) qc.invalidateQueries({ queryKey: [k] });
            setStage(5);
          }}
        />
      )}
      {stage === 5 && result && <StageResult report={result} onAnother={restart} onFixMapping={() => setStage(3)} />}
    </div>
  );
}

function ImportStepper({ stage }: { stage: Stage }) {
  return (
    <ol className="mb-5 grid grid-cols-5 gap-1.5 sm:gap-3" aria-label="Этапы загрузки">
      {STAGES.map((name, i) => {
        const n = (i + 1) as Stage;
        const done = n < stage;
        const cur = n === stage;
        return (
          <li key={name} aria-current={cur ? 'step' : undefined} className="min-w-0">
            <div className={cn('h-1.5 rounded-full', done ? 'bg-cyan' : cur ? 'bg-cyan-bright shadow-[0_0_10px_rgba(34,211,238,0.6)]' : 'bg-white/10')} />
            <p className={cn('mt-1.5 truncate text-caption font-medium', cur ? 'text-ink' : 'text-ink-3')}>
              <span className="tnum">{n}.</span> <span className="hidden sm:inline">{name}</span>
            </p>
          </li>
        );
      })}
      <li className="col-span-5 -mt-1 text-caption text-ink-2 sm:hidden" aria-hidden>
        Этап {stage} из 5: <span className="font-semibold text-ink">{STAGES[stage - 1]}</span>
      </li>
    </ol>
  );
}

function errMessage(e: unknown): string {
  return e instanceof Error ? e.message : 'Неизвестная ошибка';
}

// ---------- P07.1 ----------

const SAMPLE: Record<UploadKind, string> = {
  sales: 'Дата;Товар;Количество;Сумма;Клиент;Канал;Себестоимость;Номер чека\n01.10.2026;Кофе в зёрнах 1 кг;2;15800;Клиент 0142;Магазин;4610;Ч-1001\n02.10.2026;Чай листовой 250 г;1;3200;;Сайт;1750;Ч-1002\n',
  money: 'Дата;Приход;Расход;Статья;Контрагент\n01.10.2026;;1150000;Аренда;ИП «Арендодатель»\n03.10.2026;386400;;Выручка эквайринг;Банк\n',
};

function StageSelect({
  kind,
  setKind,
  file,
  setFile,
  loading,
  error,
  onNext,
}: {
  kind: UploadKind;
  setKind: (k: UploadKind) => void;
  file: File | null;
  setFile: (f: File | null) => void;
  loading: boolean;
  error: Error | null;
  onNext: () => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [localErr, setLocalErr] = useState<string | null>(null);

  const accept = (f: File | undefined) => {
    if (!f) return;
    if (!/\.(xlsx|csv)$/i.test(f.name)) {
      setLocalErr('Поддерживаются только файлы .xlsx и .csv.');
      return;
    }
    setLocalErr(null);
    setFile(f);
  };

  const downloadSample = () => {
    const blob = new Blob(['﻿' + SAMPLE[kind]], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = kind === 'sales' ? 'пример_продажи.csv' : 'пример_движение_денег.csv';
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Card>
      <h2 className="mb-3 text-h2 font-semibold">Что загружаем?</h2>
      <div role="radiogroup" aria-label="Тип данных" className="grid gap-3 sm:grid-cols-2">
        {KINDS.map((k) => {
          const sel = k.id === kind;
          const Icon = k.icon;
          return (
            <button
              key={k.id}
              type="button"
              role="radio"
              aria-checked={sel}
              onClick={() => setKind(k.id)}
              className={cn('flex items-start gap-3 rounded-[var(--radius-md)] border p-4 text-left transition-colors', sel ? 'border-cyan bg-cyan-soft' : 'border-line bg-white/[0.03] hover:border-line-strong')}
            >
              <span className={cn('grid size-10 shrink-0 place-items-center rounded-[10px]', sel ? 'bg-cyan text-[#00242c]' : 'bg-white/5 text-ink-2')}>
                <Icon className="size-5" aria-hidden />
              </span>
              <span>
                <span className="flex items-center gap-2 text-h3 font-semibold text-ink">
                  {k.title} <span className="font-mono text-caption font-normal text-ink-3">{k.contract}</span>
                </span>
                <span className="mt-0.5 block text-body text-ink-2">{k.text}</span>
              </span>
            </button>
          );
        })}
      </div>

      <h2 className="mt-6 mb-3 text-h2 font-semibold">Файл</h2>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e: DragEvent) => {
          e.preventDefault();
          setDrag(false);
          accept(e.dataTransfer.files?.[0]);
        }}
        className={cn('flex flex-col items-center gap-3 rounded-[var(--radius-lg)] border-2 border-dashed px-4 py-8 text-center transition-colors', drag ? 'border-cyan bg-cyan-soft' : 'border-line-strong bg-inset')}
      >
        {file ? (
          <>
            <FileSpreadsheet className="size-9 text-cyan-bright" aria-hidden />
            <div>
              <p className="font-semibold break-all text-ink">{file.name}</p>
              <p className="text-caption text-ink-3">{formatNumber(file.size / 1024, 1)} КБ</p>
            </div>
            <div className="flex gap-2">
              <Button variant="secondary" size="sm" onClick={() => inputRef.current?.click()}>Другой файл</Button>
              <Button variant="ghost" size="sm" icon={<X className="size-4" />} onClick={() => setFile(null)}>Убрать</Button>
            </div>
          </>
        ) : (
          <>
            <UploadCloud className="size-9 text-ink-3" aria-hidden />
            <div>
              <p className="font-semibold text-ink">Перетащите файл сюда</p>
              <p className="text-body text-ink-3">или выберите на устройстве · .xlsx, .csv · до 20 МБ</p>
            </div>
            <Button size="sm" onClick={() => inputRef.current?.click()}>Выбрать файл</Button>
          </>
        )}
        <input
          ref={inputRef}
          type="file"
          accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          className="sr-only"
          aria-label="Файл с данными"
          onChange={(e) => {
            accept(e.target.files?.[0]);
            e.target.value = '';
          }}
        />
      </div>

      {(localErr || error) && (
        <Notice tone="danger" className="mt-4" title="Файл не принят">
          {localErr ?? errMessage(error)}
        </Notice>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-caption text-ink-3">
        <span className="flex items-center gap-1.5">
          <ShieldCheck className="size-3.5" aria-hidden /> Исходный файл не сохраняется — только проверенные строки.
        </span>
        <button type="button" onClick={downloadSample} className="flex items-center gap-1 font-medium text-ink-accent hover:underline">
          <Download className="size-3.5" aria-hidden /> Пример файла
        </button>
      </div>

      <div className="mt-6 flex justify-end border-t border-line pt-5">
        <Button disabled={!file} loading={loading} iconRight={<ArrowRight className="size-4" />} onClick={onNext} className="w-full sm:w-auto">
          Открыть файл
        </Button>
      </div>
    </Card>
  );
}

// ---------- P07.2 ----------

function StagePreview({
  preview,
  filename,
  headerRow,
  loading,
  error,
  onReload,
  onBack,
  onNext,
}: {
  preview: UploadPreview;
  filename: string;
  headerRow: number | undefined;
  loading: boolean;
  error: Error | null;
  onReload: (opts: { sheet?: string; header_row?: number }) => void;
  onBack: () => void;
  onNext: () => void;
}) {
  const [hr, setHr] = useState(headerRow ? String(headerRow) : '');
  return (
    <Card
      title="Предварительный просмотр"
      subtitle={`${filename} · около ${formatInt(preview.rows_estimate)} ${pluralRu(preview.rows_estimate, 'строки', 'строк', 'строк')} · показаны первые ${preview.sample_rows.length}`}
    >
      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        {preview.sheets.length > 1 && (
          <Field label="Лист книги">
            {({ id }) => (
              <Select id={id} value={preview.sheet ?? ''} disabled={loading} onChange={(e) => onReload({ sheet: e.target.value, header_row: hr ? Number(hr) : undefined })}>
                {preview.sheets.map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </Select>
            )}
          </Field>
        )}
        <Field label="Строка заголовка" hint="Если над таблицей есть шапка отчёта — укажите номер строки с названиями столбцов.">
          {({ id, describedBy }) => (
            <div className="flex gap-2">
              <TextInput id={id} aria-describedby={describedBy} inputMode="numeric" placeholder="авто" value={hr} onChange={(e) => setHr(e.target.value.replace(/\D/g, ''))} className="tnum w-28" />
              <Button variant="secondary" disabled={loading} onClick={() => onReload({ sheet: preview.sheet ?? undefined, header_row: hr ? Math.max(1, Number(hr)) : undefined })}>
                Применить
              </Button>
            </div>
          )}
        </Field>
      </div>
      {error && <Notice tone="danger" className="mb-4" title="Файл не перечитан">{errMessage(error)}</Notice>}
      <DataTable columns={preview.columns} rows={preview.sample_rows} firstRow={(headerRow ?? 1) + 1} />
      <p className="mt-3 text-caption text-ink-3">Проверьте, что это нужный файл и столбцы прочитаны правильно. На следующем шаге свяжем столбцы с полями системы.</p>
      <div className="mt-6 flex flex-col-reverse gap-3 border-t border-line pt-5 sm:flex-row sm:justify-between">
        <Button variant="secondary" icon={<ArrowLeft className="size-4" />} onClick={onBack}>Другой файл</Button>
        <Button iconRight={<ArrowRight className="size-4" />} onClick={onNext} disabled={loading}>К сопоставлению столбцов</Button>
      </div>
    </Card>
  );
}

function DataTable({ columns, rows, firstRow = 2 }: { columns: string[]; rows: (string | null)[][]; firstRow?: number }) {
  return (
    <div className="overflow-x-auto rounded-[var(--radius-md)] border border-line" tabIndex={0} role="region" aria-label="Строки файла">
      <table className="w-full min-w-max text-left text-body">
        <thead className="bg-white/[0.04] text-caption text-ink-2">
          <tr>
            <th className="px-3 py-2 font-medium text-ink-3">#</th>
            {columns.map((c) => (
              <th key={c} className="px-3 py-2 font-medium whitespace-nowrap">{c}</th>
            ))}
          </tr>
        </thead>
        <tbody className="tnum">
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-line">
              <td className="px-3 py-1.5 text-ink-3">{i + firstRow}</td>
              {columns.map((_, j) => (
                <td key={j} className="px-3 py-1.5 whitespace-nowrap text-ink">{r[j] ?? <span className="text-ink-3">—</span>}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------- P07.3 ----------

function ColumnSelect({ label, value, columns, onChange, required, invalid }: { label: string; value: string | undefined; columns: string[]; onChange: (v: string | undefined) => void; required?: boolean; invalid?: boolean }) {
  return (
    <Select aria-label={`Столбец для поля «${label}»`} value={value ?? ''} invalid={invalid} onChange={(e) => onChange(e.target.value || undefined)}>
      <option value="">{required ? 'Выберите столбец' : 'Нет в файле'}</option>
      {columns.map((c) => (
        <option key={c} value={c}>{c}</option>
      ))}
    </Select>
  );
}

function StageMapping({
  kind,
  preview,
  state,
  setState,
  headerRow,
  serverNote,
  loading,
  error,
  onBack,
  onNext,
}: {
  kind: UploadKind;
  preview: UploadPreview;
  state: MappingState;
  setState: (s: MappingState) => void;
  headerRow: number | undefined;
  serverNote: string | null;
  loading: boolean;
  error: Error | null;
  onBack: () => void;
  onNext: () => void;
}) {
  const cm = useMemo(() => buildMapping(kind, state, preview, headerRow), [kind, state, preview, headerRow]);
  const problems = mappingProblems(cm);
  const used = Object.values(cm.mapping) as string[];
  const dup = new Set(used.filter((c, i) => used.indexOf(c) !== i));
  const setField = (f: FieldKey, v: string | undefined) => setState({ ...state, fields: { ...state.fields, [f]: v } });
  const sampleOf = (col: string | undefined) => {
    if (!col) return null;
    const j = preview.columns.indexOf(col);
    const vals = preview.sample_rows.slice(0, 3).map((r) => r[j]).filter(Boolean);
    return vals.length ? vals.join(' · ') : null;
  };
  // Значения столбца направления из первых строк файла.
  const dirCol = state.fields.direction;
  const dirValues = useMemo(() => {
    if (!dirCol) return [] as string[];
    const j = preview.columns.indexOf(dirCol);
    return [...new Set(preview.sample_rows.map((r) => r[j]).filter((v): v is string => !!v))].slice(0, 8);
  }, [dirCol, preview]);
  useEffect(() => {
    if (kind !== 'money' || state.way !== 'column' || !dirValues.length) return;
    const missing = dirValues.filter((v) => !(v in state.dirValues));
    if (!missing.length) return;
    const next = { ...state.dirValues };
    for (const v of missing) next[v] = IN_WORDS.test(v) ? 'in' : OUT_WORDS.test(v) ? 'out' : '';
    setState({ ...state, dirValues: next });
  }, [dirValues, kind, state, setState]);

  const row = (spec: FieldSpec, required = false) => {
    const val = state.fields[spec.field];
    return (
      <li key={spec.field} className="grid gap-2 py-3 first:pt-0 sm:grid-cols-[minmax(0,1fr)_minmax(0,260px)] sm:items-center sm:gap-4">
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-2 text-[14px] font-semibold text-ink">
            {spec.label}
            {required ? <Badge tone="accent">обязательно</Badge> : <span className="text-caption font-normal text-ink-3">необязательно</span>}
            <code className="font-mono text-caption font-normal text-ink-3">{spec.field}</code>
          </p>
          <p className="text-caption text-ink-3">{spec.hint}</p>
          {sampleOf(val) && <p className="mt-0.5 truncate text-caption text-ink-2">Пример: {sampleOf(val)}</p>}
        </div>
        <div>
          <ColumnSelect label={spec.label} value={val} columns={preview.columns} required={required} invalid={(required && !val) || (!!val && dup.has(val))} onChange={(v) => setField(spec.field, v)} />
          {!!val && dup.has(val) && <p className="mt-1 text-caption text-danger">Этот столбец уже выбран для другого поля</p>}
        </div>
      </li>
    );
  };

  return (
    <Card title="Сопоставление столбцов" subtitle="Свяжите столбцы файла с полями системы. Мы подобрали варианты по названиям — проверьте их.">
      {serverNote && (
        <Notice tone="warning" className="mb-4" title="Сопоставление нужно подтвердить">
          {serverNote}
        </Notice>
      )}
      <ul className="flex flex-col divide-y divide-white/[0.06]">
        {row((kind === 'sales' ? SALES_FIELDS : MONEY_FIELDS)[0], true)}
        {kind === 'sales' && row(SALES_FIELDS[1], true)}
      </ul>

      {kind === 'sales' ? (
        <fieldset className="mt-3 min-w-0 rounded-[var(--radius-md)] border border-line p-3 sm:p-4">
          <legend className="px-1 text-[14px] font-semibold text-ink">Сумма продажи</legend>
          <Segmented
            label="Откуда сумма"
            value={state.amountFrom}
            onChange={(v) => setState({ ...state, amountFrom: v })}
            options={[
              { value: 'amount', label: 'Столбец «Сумма»' },
              { value: 'unit_price', label: 'Столбец «Цена»' },
            ]}
          />
          <p className="mt-2 text-caption text-ink-3">
            {state.amountFrom === 'amount' ? 'Сумма строки в валюте компании.' : 'Цена за единицу: сумма посчитается как цена × количество (без количества — цена × 1).'}
          </p>
          <div className="mt-2 sm:max-w-[260px]">
            <ColumnSelect label={state.amountFrom === 'amount' ? 'Сумма' : 'Цена'} value={state.fields[state.amountFrom]} columns={preview.columns} required invalid={!state.fields[state.amountFrom]} onChange={(v) => setField(state.amountFrom, v)} />
          </div>
        </fieldset>
      ) : (
        <fieldset className="mt-3 min-w-0 rounded-[var(--radius-md)] border border-line p-3 sm:p-4">
          <legend className="px-1 text-[14px] font-semibold text-ink">Сумма и направление — один способ</legend>
          <div className="-mx-1 overflow-x-auto px-1">
            <div className="min-w-max">
              <Segmented
                label="Способ направления"
                value={state.way}
                onChange={(v) => setState({ ...state, way: v })}
                options={[
                  { value: 'column', label: 'Столбец «Приход/Расход»' },
                  { value: 'columns', label: 'Два столбца' },
                  { value: 'sign', label: 'Знак суммы' },
                ]}
              />
            </div>
          </div>
          {state.way === 'column' && (
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <div>
                <p className="mb-1 text-caption text-ink-2">Сумма (положительная)</p>
                <ColumnSelect label="Сумма" value={state.fields.amount} columns={preview.columns} required invalid={!state.fields.amount} onChange={(v) => setField('amount', v)} />
              </div>
              <div>
                <p className="mb-1 text-caption text-ink-2">Столбец направления</p>
                <ColumnSelect label="Направление" value={state.fields.direction} columns={preview.columns} required invalid={!state.fields.direction} onChange={(v) => setField('direction', v)} />
              </div>
              {dirValues.length > 0 && (
                <div className="sm:col-span-2">
                  <p className="mb-1.5 text-caption text-ink-2">Что означают значения столбца «{dirCol}»</p>
                  <ul className="grid gap-2 sm:grid-cols-2">
                    {dirValues.map((v) => (
                      <li key={v} className="flex items-center justify-between gap-2 rounded-[8px] border border-line bg-white/[0.02] px-3 py-1.5">
                        <span className="truncate text-body text-ink">{v}</span>
                        <Select
                          aria-label={`Значение «${v}»`}
                          value={state.dirValues[v] ?? ''}
                          onChange={(e) => setState({ ...state, dirValues: { ...state.dirValues, [v]: e.target.value as 'in' | 'out' | '' } })}
                          className="h-9 w-36"
                        >
                          <option value="">Не учитывать</option>
                          <option value="in">Приход</option>
                          <option value="out">Расход</option>
                        </Select>
                      </li>
                    ))}
                  </ul>
                  <p className="mt-1.5 text-caption text-ink-3">Строки с другими значениями будут отброшены с пометкой «неизвестное направление».</p>
                </div>
              )}
            </div>
          )}
          {state.way === 'columns' && (
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <div>
                <p className="mb-1 text-caption text-ink-2">Приход</p>
                <ColumnSelect label="Приход" value={state.fields.amount_in} columns={preview.columns} required invalid={!state.fields.amount_in} onChange={(v) => setField('amount_in', v)} />
              </div>
              <div>
                <p className="mb-1 text-caption text-ink-2">Расход</p>
                <ColumnSelect label="Расход" value={state.fields.amount_out} columns={preview.columns} required invalid={!state.fields.amount_out} onChange={(v) => setField('amount_out', v)} />
              </div>
              <p className="text-caption text-ink-3 sm:col-span-2">Направление — по тому, какой столбец заполнен. Заполнены оба или ни один — строка отбрасывается.</p>
            </div>
          )}
          {state.way === 'sign' && (
            <div className="mt-3 sm:max-w-[260px]">
              <p className="mb-1 text-caption text-ink-2">Сумма со знаком</p>
              <ColumnSelect label="Сумма" value={state.fields.amount} columns={preview.columns} required invalid={!state.fields.amount} onChange={(v) => setField('amount', v)} />
              <p className="mt-1.5 text-caption text-ink-3">Больше нуля — приход, меньше — расход; сохраняется модуль суммы.</p>
            </div>
          )}
        </fieldset>
      )}

      <ul className="mt-3 flex flex-col divide-y divide-white/[0.06]">{(kind === 'sales' ? SALES_FIELDS.slice(2) : MONEY_FIELDS.slice(1)).map((f) => row(f))}</ul>

      <details className="mt-3 rounded-[var(--radius-md)] border border-line px-3 py-2">
        <summary className="cursor-pointer text-body font-medium text-ink-2">Формат дат и чисел</summary>
        <div className="mt-3 grid gap-3 pb-1 sm:grid-cols-2">
          <Field label="Формат даты">
            {({ id }) => (
              <Select id={id} value={state.dateFormat} onChange={(e) => setState({ ...state, dateFormat: e.target.value })}>
                <option value="">Определить автоматически</option>
                <option value="%d.%m.%Y">ДД.ММ.ГГГГ</option>
                <option value="%Y-%m-%d">ГГГГ-ММ-ДД</option>
                <option value="%d/%m/%Y">ДД/ММ/ГГГГ</option>
                <option value="%m/%d/%Y">ММ/ДД/ГГГГ</option>
              </Select>
            )}
          </Field>
          <Field label="Десятичный разделитель">
            {({ id }) => (
              <Select id={id} value={state.decimal} onChange={(e) => setState({ ...state, decimal: e.target.value as MappingState['decimal'] })}>
                <option value="">Определить автоматически</option>
                <option value=",">Запятая: 1 234,56</option>
                <option value=".">Точка: 1234.56</option>
              </Select>
            )}
          </Field>
        </div>
      </details>

      {error && (
        <Notice tone="danger" className="mt-4" title="Загрузка не начата">
          {errMessage(error)}
        </Notice>
      )}
      <div className="mt-6 flex flex-col-reverse gap-3 border-t border-line pt-5 sm:flex-row sm:items-center sm:justify-between">
        <Button variant="secondary" icon={<ArrowLeft className="size-4" />} onClick={onBack}>Назад</Button>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          {problems.length > 0 && <span className="text-caption text-warning">Чтобы продолжить: {problems.join('; ')}</span>}
          <Button disabled={problems.length > 0} loading={loading} iconRight={<ArrowRight className="size-4" />} onClick={onNext}>
            Загрузить и проверить
          </Button>
        </div>
      </div>
    </Card>
  );
}

// ---------- P07.4 ----------

function StageProcessing({ uploadId, onDone }: { uploadId: string; onDone: (r: UploadReport) => void }) {
  const q = useQuery({
    queryKey: qk.upload(uploadId),
    queryFn: () => api.uploads.get(uploadId),
    refetchInterval: (query) => (query.state.data?.status === 'processing' ? 800 : false),
  });
  useEffect(() => {
    if (q.data && q.data.status !== 'processing') onDone(q.data);
  }, [q.data, onDone]);
  return (
    <Card>
      <div className="flex flex-col items-center gap-3 py-8 text-center" role="status" aria-live="polite">
        {q.isError ? (
          <>
            <XCircle className="size-10 text-danger" aria-hidden />
            <p className="text-h3 font-semibold">Не удалось узнать статус загрузки</p>
            <p className="text-body text-ink-2">{q.error.message}</p>
            <Button variant="secondary" icon={<RefreshCw className="size-4" />} onClick={() => q.refetch()}>Повторить</Button>
          </>
        ) : (
          <>
            <Loader2 className="size-10 animate-spin text-cyan-bright" aria-hidden />
            <p className="text-h3 font-semibold">Проверяем и загружаем строки</p>
            <p className="max-w-md text-body text-ink-2">
              Даты, суммы, пропуски, дубликаты и строки, которые уже есть в базе. {q.data ? `Строк в файле: ${formatInt(q.data.rows_total)}.` : ''} После загрузки показатели пересчитаются.
            </p>
          </>
        )}
      </div>
    </Card>
  );
}

// ---------- P07.5 ----------

const REDIRECT_SECONDS = 6;

function StageResult({ report, onAnother, onFixMapping }: { report: UploadReport; onAnother: () => void; onFixMapping: () => void }) {
  const navigate = useNavigate();
  const failed = report.status === 'failed';
  const fileIssues = report.issues.filter((i) => i.column === null && FILE_LEVEL_CODES.has(i.code));
  const rowIssues = report.issues.filter((i) => !fileIssues.includes(i));
  const hasProblems = report.issues.some((i) => i.severity !== 'info') || !!report.unmapped_categories?.length;
  const [left, setLeft] = useState(REDIRECT_SECONDS);
  const [paused, setPaused] = useState(hasProblems || failed);

  useEffect(() => {
    if (paused) return;
    if (left <= 0) {
      navigate('/dashboard', { state: { fromImport: report.upload_id } });
      return;
    }
    const t = setTimeout(() => setLeft((l) => l - 1), 1000);
    return () => clearTimeout(t);
  }, [left, paused, navigate, report.upload_id]);

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <div className="flex flex-col items-center gap-3 py-2 text-center" role="status" aria-live="polite">
          <span className={cn('grid size-14 place-items-center rounded-full', failed ? 'bg-danger-soft text-danger' : 'bg-positive-soft text-positive')}>
            {failed ? <FileWarning className="size-8" aria-hidden /> : <CheckCircle2 className="size-8" aria-hidden />}
          </span>
          <h2 className="text-h1 font-semibold">{failed ? 'Файл не загружен' : 'Данные загружены'}</h2>
          <p className="max-w-xl text-body-lg text-ink-2">{report.error_message_ru ?? report.summary_ru ?? report.filename}</p>
          <dl className="mt-2 grid w-full max-w-2xl grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="Строк в файле" value={formatInt(report.rows_total)} />
            <Stat label="Загружено" value={formatInt(report.rows_loaded)} tone={report.rows_loaded ? 'positive' : undefined} />
            <Stat label="Отброшено" value={formatInt(report.rows_dropped)} tone={report.rows_dropped ? 'danger' : undefined} />
            <Stat label="Точные дубли в файле" value={formatInt(report.exact_duplicate_rows ?? 0)} tone={report.exact_duplicate_rows ? 'warning' : undefined} hint="Загружены: одинаковые строки бывают законно" />
          </dl>
          {report.period_from && (
            <p className="text-body text-ink-3">
              Период: {report.period_from === report.period_to ? formatPeriod(report.period_from) : `${formatPeriod(report.period_from)} — ${formatPeriod(report.period_to)}`}
            </p>
          )}
          {!failed && <p className="text-body text-ink-3">{paused ? 'Проверьте замечания ниже.' : `Переход на главную через ${left} с…`}</p>}
          <div className="flex flex-col gap-2 sm:flex-row">
            {failed ? (
              <Button icon={<ArrowLeft className="size-4" />} onClick={onFixMapping}>Исправить сопоставление</Button>
            ) : (
              <Button iconRight={<ArrowRight className="size-4" />} onClick={() => navigate('/dashboard', { state: { fromImport: report.upload_id } })}>На главную</Button>
            )}
            <Button
              variant="secondary"
              icon={<RefreshCw className="size-4" />}
              onClick={() => {
                setPaused(true);
                onAnother();
              }}
            >
              Загрузить ещё файл
            </Button>
            {!paused && <Button variant="ghost" onClick={() => setPaused(true)}>Остаться здесь</Button>}
          </div>
        </div>
      </Card>

      {fileIssues.length > 0 && <FileIssues issues={fileIssues} />}
      {rowIssues.length > 0 && <RowIssues issues={rowIssues} />}
      {report.unmapped_categories && report.unmapped_categories.length > 0 && <UnmappedCategories items={report.unmapped_categories} />}
    </div>
  );
}

function Stat({ label, value, tone, hint }: { label: string; value: string; tone?: 'positive' | 'danger' | 'warning'; hint?: string }) {
  return (
    <div className="rounded-[var(--radius-md)] border border-line bg-white/[0.03] p-3 text-left" title={hint}>
      <dt className="text-caption text-ink-3">{label}</dt>
      <dd className={cn('tnum mt-0.5 text-[22px] font-bold', tone === 'positive' ? 'text-positive' : tone === 'danger' ? 'text-danger' : tone === 'warning' ? 'text-warning' : 'text-ink')}>{value}</dd>
    </div>
  );
}

type Issue = UploadReport['issues'][number];

const SEVERITY_TONE = { error: 'danger', warning: 'warning', info: 'info' } as const;
const SEVERITY_LABEL = { error: 'Строки отброшены', warning: 'Проверьте', info: 'Сведения' };

/** Коды уровня файла (R9): column = null, относятся ко всему файлу или к сопоставлению. */
export function FileIssues({ issues }: { issues: Issue[] }) {
  return (
    <Card title="О файле в целом" subtitle="Замечания уровня файла: способ сопоставления, пропуски месяцев, валюта. Строки при этом загружены (кроме «файл не загружен»).">
      <ul className="flex flex-col gap-2">
        {issues.map((i) => (
          <li key={i.code} className={cn('flex items-start gap-2.5 rounded-[var(--radius-md)] border px-3 py-2.5', i.severity === 'error' ? 'border-danger/30 bg-danger-soft' : 'border-line bg-white/[0.02]')}>
            {i.severity === 'error' ? <XCircle className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden /> : <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />}
            <span className="min-w-0 text-body">
              <span className="text-ink">{i.message_ru}</span>
              <span className="mt-0.5 block font-mono text-caption text-ink-3">{i.code} · {formatInt(i.count)}</span>
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** Построчные замечания: сгруппированы по коду и столбцу, с примерами строк. */
export function RowIssues({ issues }: { issues: Issue[] }) {
  return (
    <Card title="По строкам" subtitle="Ошибки — строка отброшена; предупреждения — строка загружена, но её стоит проверить.">
      <div className="overflow-x-auto rounded-[var(--radius-md)] border border-line" tabIndex={0} role="region" aria-label="Замечания по строкам">
        <table className="w-full min-w-[560px] text-left text-body">
          <thead className="bg-white/[0.04] text-caption text-ink-2">
            <tr>
              <th className="px-3 py-2 font-medium">Что</th>
              <th className="px-3 py-2 font-medium">Столбец</th>
              <th className="px-3 py-2 text-right font-medium">Строк</th>
              <th className="px-3 py-2 font-medium">Например</th>
            </tr>
          </thead>
          <tbody>
            {issues.map((i, k) => (
              <tr key={k} className="border-t border-line align-top">
                <td className="px-3 py-2">
                  <Badge tone={SEVERITY_TONE[i.severity]} className="mb-1">{SEVERITY_LABEL[i.severity]}</Badge>
                  <span className="block text-ink">{i.message_ru}</span>
                </td>
                <td className="px-3 py-2 text-ink-2">{i.column ?? '—'}</td>
                <td className="tnum px-3 py-2 text-right text-ink">{formatInt(i.count)}</td>
                <td className="tnum px-3 py-2 text-ink-2">{i.example_rows.length ? i.example_rows.map((r) => formatInt(r)).join(', ') : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/** Статьи без класса: класс по умолчанию; можно сразу задать класс (PUT /category-map). */
function UnmappedCategories({ items }: { items: NonNullable<UploadReport['unmapped_categories']> }) {
  const qc = useQueryClient();
  const [classes, setClasses] = useState<Record<string, CostClass>>(() => Object.fromEntries(items.map((u) => [`${u.direction}|${u.category}`, u.suggested_cost_class ?? (u.direction === 'in' ? 'revenue' : 'opex')])));
  const save = useMutation({
    mutationFn: () => api.categoryMap.put(items.map((u) => ({ direction: u.direction, category: u.category, cost_class: classes[`${u.direction}|${u.category}`] }) satisfies CategoryMapEntry)),
    onSuccess: () => {
      for (const k of DATA_DEPENDENT) qc.invalidateQueries({ queryKey: [k] });
    },
  });
  return (
    <Card title="Статьи без класса" subtitle="Им присвоен класс по умолчанию (приход — выручка, расход — операционный расход). Уточните класс, чтобы прибыль и расходы считались верно.">
      <ul className="flex flex-col divide-y divide-white/[0.06]">
        {items.map((u) => {
          const key = `${u.direction}|${u.category}`;
          const options = u.direction === 'in' ? COST_CLASS_IN : COST_CLASS_OUT;
          return (
            <li key={key} className="flex flex-col gap-2 py-2.5 sm:flex-row sm:items-center sm:justify-between">
              <span className="min-w-0">
                <span className="font-semibold text-ink">{u.category}</span>
                <span className="ml-2 text-caption text-ink-3">{u.direction === 'in' ? 'приход' : 'расход'} · {formatInt(u.rows)} {pluralRu(u.rows, 'строка', 'строки', 'строк')}</span>
              </span>
              <Select aria-label={`Класс статьи «${u.category}»`} value={classes[key]} onChange={(e) => setClasses({ ...classes, [key]: e.target.value as CostClass })} className="h-9 sm:w-64">
                {options.map((c) => (
                  <option key={c} value={c}>{COST_CLASS_LABELS[c]}</option>
                ))}
              </Select>
            </li>
          );
        })}
      </ul>
      {save.isError && <Notice tone="danger" className="mt-3" title="Классы не сохранены">{save.error.message}</Notice>}
      {save.isSuccess && <Notice tone="success" className="mt-3" title="Классы сохранены, показатели пересчитаны" />}
      <div className="mt-4">
        <Button loading={save.isPending} onClick={() => save.mutate()}>Сохранить классы статей</Button>
      </div>
    </Card>
  );
}

