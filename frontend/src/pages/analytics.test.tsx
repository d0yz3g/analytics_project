/**
 * Аналитические страницы на мок-API v1.2.4 и настоящих данных модулей (mock_data_v1.2.3, пять наборов): P05–P11.
 * Проверяются требования переделки: реестр из API (29 ключей, better, formula_ru), отклонения
 * «лучше ожидаемого» отдельно от тревог (R20), «месяц неполный», колесо без общего балла,
 * none_reason_ru и тренд оси, P11 из Report, загрузка с ColumnMapping (R21), формат «−14,6 %».
 */
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { resetDb } from '../mocks/db';
import { setScenario } from '../mocks/scenario';
import { contractViolations } from '../mocks/server';
import { FULL_ANSWERS, loginDemo, renderAt, testApi, userWithCompany } from '../test/render';

beforeEach(() => {
  resetDb();
  setScenario('normal');
  contractViolations.length = 0;
});
afterEach(() => expect(contractViolations).toEqual([]));

async function readyUser() {
  await userWithCompany();
  await testApi.profile.putAnswers({ answers: { ...FULL_ANSWERS } as never });
  const card = await testApi.profile.generateCard();
  await testApi.profile.putCard(card);
}

describe('без данных', () => {
  it('P05 объясняет, что данных нет, и не показывает нули', async () => {
    await readyUser();
    renderAt('/dashboard');
    expect(await screen.findByText('Пока нет данных для показателей')).toBeInTheDocument();
    expect(screen.queryByText(/0\s?₸/)).toBeNull();
  });

  it('P09: предварительное колесо, ось без оценки с причиной, общего балла нет', async () => {
    await readyUser();
    renderAt('/wheel');
    expect(await screen.findByText(/Предварительная оценка по анкете/)).toBeInTheDocument();
    expect(screen.getByText(/Оценивается только по данным/)).toBeInTheDocument();
    expect(screen.queryByText(/Общий баланс/i)).toBeNull();
  });

  it('P10: доступность из DataCoverage — каких данных не хватает', async () => {
    await readyUser();
    renderAt('/diagnosis');
    expect(await screen.findByText('Недостаточно данных для этой диагностики')).toBeInTheDocument();
    expect(screen.getByText('Загрузите продажи.')).toBeInTheDocument();
  });

  it('P08 — пустая история', async () => {
    await readyUser();
    renderAt('/uploads');
    expect(await screen.findByText('Загрузок пока нет')).toBeInTheDocument();
  });
});

describe('P07 загрузка: preview → ColumnMapping → POST /uploads → опрос', () => {
  it('продажи с «Ценой» без количества: 5 этапов, коды уровня файла отдельно от построчных', async () => {
    await readyUser();
    const user = userEvent.setup();
    renderAt('/import');
    const file = new File(['Дата;Товар;Цена\n01.10.2026;Кофе;1500\n02.10.2026;Чай;700\n02.10.2026;Чай;700\nабв;Кофе;1\n'], 'продажи.csv', { type: 'text/csv' });
    await user.upload(await screen.findByLabelText('Файл с данными'), file);
    await user.click(screen.getByRole('button', { name: /Открыть файл/ }));
    await screen.findByText('Предварительный просмотр');
    await user.click(screen.getByRole('button', { name: /К сопоставлению столбцов/ }));
    await screen.findByText('Сопоставление столбцов');
    expect(screen.getByRole('tab', { name: 'Столбец «Цена»' })).toHaveAttribute('aria-selected', 'true');
    await user.click(screen.getByRole('button', { name: /Загрузить и проверить/ }));
    expect(await screen.findByText('Данные загружены', {}, { timeout: 5000 })).toBeInTheDocument();
    const fileCard = screen.getByText('О файле в целом').closest('section')!;
    expect(within(fileCard).getByText(/количество 1/)).toBeInTheDocument();
    expect(within(fileCard).getByText(/«Цена» × «Количество»/)).toBeInTheDocument();
    const rowCard = screen.getByText('По строкам').closest('section')!;
    expect(within(rowCard).getByText(/Не удалось прочитать дату/)).toBeInTheDocument();
    expect(within(rowCard).getByText(/Повторяющиеся строки/)).toBeInTheDocument();
    const cov = await testApi.data.coverage();
    expect(cov.sales?.rows).toBe(3);
  });

  it('деньги: способ направления «Столбец», значения Приход/Расход подбираются; без способа — нельзя отправить', async () => {
    await readyUser();
    const user = userEvent.setup();
    renderAt('/import');
    await user.click(await screen.findByRole('radio', { name: /Движение денег/ }));
    const file = new File(['Дата;Сумма;Тип;Статья\n01.10.2026;1000;Приход;Выручка\n02.10.2026;300;Расход;Аренда\n'], 'деньги.csv', { type: 'text/csv' });
    await user.upload(screen.getByLabelText('Файл с данными'), file);
    await user.click(screen.getByRole('button', { name: /Открыть файл/ }));
    await user.click(await screen.findByRole('button', { name: /К сопоставлению столбцов/ }));
    expect(await screen.findByLabelText('Значение «Приход»')).toHaveValue('in');
    expect(screen.getByLabelText('Значение «Расход»')).toHaveValue('out');
    await user.click(screen.getByRole('tab', { name: 'Два столбца' }));
    expect(screen.getByRole('button', { name: /Загрузить и проверить/ })).toBeDisabled();
    expect(screen.getByText(/выберите оба столбца/)).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: 'Столбец «Приход/Расход»' }));
    await user.click(screen.getByRole('button', { name: /Загрузить и проверить/ }));
    expect(await screen.findByText('Данные загружены', {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByText('Статьи без класса')).toBeInTheDocument();
  });

  it('не принимает файл другого формата', async () => {
    await readyUser();
    const user = userEvent.setup({ applyAccept: false });
    renderAt('/import');
    await user.upload(await screen.findByLabelText('Файл с данными'), new File(['x'], 'отчёт.pdf'));
    expect(screen.getByText('Поддерживаются только файлы .xlsx и .csv.')).toBeInTheDocument();
  });
});

describe('демо-компания «кофейня» (данные Ч7, Ч17, Ч8, Ч9)', () => {
  beforeEach(async () => {
    await loginDemo('coffee');
  });

  it('P05: показатели в формате «+10,8 %», колесо без общего балла', async () => {
    renderAt('/dashboard');
    expect((await screen.findAllByText(/^12,7\sмлн\s₸$/)).length).toBeGreaterThan(0);
    expect(screen.getByText(/^\+10,8\s%\sк пред\. мес\.$/)).toBeInTheDocument();
    expect(screen.queryByText(/ОБЩИЙ БАЛАНС/)).toBeNull();
    expect(screen.queryByText(/-\d+\.\d%/)).toBeNull();
  });

  it('P05: отклонения Ч7 — тревоги отдельно от «лучше ожидаемого» (R20)', async () => {
    renderAt('/dashboard');
    const alarms = (await screen.findByText('Тревоги')).closest('section')!;
    expect((await within(alarms).findAllByText(/Выручка: ниже ожидаемого/)).length).toBeGreaterThan(0);
    const better = screen.getByText('Лучше ожидаемого и без оценки').closest('section')!;
    expect(within(better).getAllByText(/Себестоимость: ниже ожидаемого/).length).toBeGreaterThan(0);
    expect(within(alarms).queryByText(/Себестоимость: ниже ожидаемого/)).toBeNull();
  });

  it('P05: неполный месяц помечается (ноябрь, загруженный сверх данных, считает engine)', async () => {
    const file = new File(['Дата;Товар;Количество;Сумма\n02.11.2026;Капучино;10;12000\n05.11.2026;Латте;8;10400\n'], 'продажи_ноябрь.csv', { type: 'text/csv' });
    const up = await testApi.uploads.create(file, { kind: 'sales', mapping: { date: 'Дата', product: 'Товар', quantity: 'Количество', amount: 'Сумма' } });
    await testApi.uploads.get(up.upload_id!);
    renderAt('/dashboard');
    const select = await screen.findByLabelText('Отчётный период');
    expect(within(select).getByRole('option', { name: 'Ноябрь 2026 (неполный)' })).toBeInTheDocument();
    fireEvent.change(select, { target: { value: '2026-11' } });
    expect(await screen.findByText('Ноябрь 2026 — месяц неполный')).toBeInTheDocument();
  });

  it('P06: 29 показателей реестра по направлениям, налоги есть, формула как подсказка', async () => {
    const user = userEvent.setup();
    renderAt('/monitoring?key=tax');
    expect(await screen.findByRole('heading', { name: 'Налоги' })).toBeInTheDocument();
    expect(screen.getByText('Как считается')).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: 'Клиенты и маркетинг' }));
    expect(screen.getAllByText('нужен столбец «Клиент» в продажах').length).toBe(6);
    await user.click(screen.getByRole('tab', { name: /Лучше ожидаемого/ }));
    expect(screen.getAllByText(/Себестоимость: ниже ожидаемого/).length).toBeGreaterThan(0);
  });

  it('P09: полное колесо Ч17 — 9 осей, тренд, драйверы с метрикой, ТРИЗ-пример с пометкой «предположение»', async () => {
    renderAt('/wheel');
    expect(await screen.findByText(/Полная оценка · Октябрь 2026/)).toBeInTheDocument();
    expect(screen.getAllByRole('article').length).toBeGreaterThanOrEqual(9);
    expect((await screen.findAllByLabelText('Тренд оси за последние снимки')).length).toBe(9);
    // Ч17 заполняет metric и value у драйверов: показывается значение показателя.
    const vp = screen.getByText('Главный товар дал 19,6 % выручки (в среднем за 3 месяца)').closest('li')!;
    expect(within(vp).getByText('данные')).toHaveAttribute('title', 'Метрика драйвера: top_product_share');
    expect(within(screen.getByText('По анкете клиенты: частные лица').closest('li')!).getByText('анкета')).toBeInTheDocument();
    expect(screen.getByText('Это предположения, а не установленные причины')).toBeInTheDocument();
    expect(screen.queryByText(/Общий баланс/i)).toBeNull();
  });

  it('P09: ранний снимок Ч17 — ось без оценки показывает none_reason_ru', async () => {
    const list = await testApi.wheel.list();
    const snaps = await Promise.all(list.map((x) => testApi.wheel.get(x.snapshot_id)));
    const withNone = snaps.find((s) => s.kind === 'full' && s.axes.some((a) => a.source === 'none'))!;
    const axis = withNone.axes.find((a) => a.source === 'none')!;
    renderAt('/wheel');
    fireEvent.change(await screen.findByLabelText('Снимок колеса'), { target: { value: withNone.snapshot_id } });
    expect((await screen.findAllByText(axis.none_reason_ru!)).length).toBeGreaterThan(0);
  });

  it('P10 → P11: запуск по отклонению передаёт anomaly_id, отчёт Ч9 из набора', async () => {
    const user = userEvent.setup();
    const anomaly = (await testApi.anomalies.list()).find((a) => a.period === '2026-08' && a.indicator_key === 'revenue')!;
    const r = renderAt(`/diagnosis?type=sales_drop&period=2026-08&anomaly=${anomaly.anomaly_id}`);
    expect(await screen.findByText(/Запуск по отклонению: Выручка, Август 2026/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Запустить диагностику/ }));
    await waitFor(() => expect(r.state.location.pathname).toMatch(/^\/diagnosis\/[0-9a-f-]{36}$/), { timeout: 5000 });
    const id = r.state.location.pathname.split('/').pop()!;
    expect((await testApi.diagnoses.get(id)).anomaly_id).toBe(anomaly.anomaly_id);
    expect(await screen.findByText('Снижение продаж: август 2026 (сравнение с июлем 2026)')).toBeInTheDocument();
    expect(screen.getAllByText('−2 223 866 ₸').length).toBeGreaterThan(0);
    expect(screen.getByText('Просел один канал продаж')).toBeInTheDocument();
    expect(screen.getByText(/Числа сверены с расчётом/)).toBeInTheDocument();
  });

  it('P11: ошибка сверки отчёта (500) — понятная ошибка и повтор', async () => {
    const list = await testApi.diagnoses.list();
    setScenario('report_error');
    renderAt(`/diagnosis/${list[0].diagnosis_id}`);
    expect(await screen.findByText('Отчёт не построен')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Повторить' })).toBeInTheDocument();
  });
});

describe('другие наборы', () => {
  it('стройматериалы — P08: точные дубли, коды уровня файла отдельно, удаление загрузки с подтверждением', async () => {
    await loginDemo('stroymat');
    const user = userEvent.setup();
    renderAt('/uploads');
    await user.click(await screen.findByRole('button', { name: /sales_2024\.xlsx/ }));
    expect(screen.getByText('О файле в целом')).toBeInTheDocument();
    // Тексты замечаний — из UploadReport Ч6 как есть.
    expect(screen.getByText(/^74 строки полностью совпадают с другими строками файла/)).toBeInTheDocument();
    expect(screen.getByText(/^Возвратов \(отрицательные количество и сумма\): 95/)).toBeInTheDocument();
    const before = (await testApi.uploads.list()).length;
    await user.click(screen.getAllByRole('button', { name: 'Удалить загрузку' })[0]);
    await user.click(screen.getByRole('button', { name: 'Удалить' }));
    await waitFor(async () => expect((await testApi.uploads.list()).length).toBe(before - 1));
  });

  it.each([
    ['cosmetics', 'Снижение продаж: сентябрь 2026 (сравнение с августом 2026)'],
    ['stroymat', 'Снижение прибыли: июнь 2026 (сравнение с маем 2026)'],
    ['mebel', 'Рост расходов: май 2026 (сравнение с апрелем 2026)'],
    ['agency', 'Нехватка денег: сентябрь 2026 (сравнение с сентябрём 2025)'],
  ] as const)('%s — P11 показывает отчёт Ч9 из набора', async (id, title) => {
    await loginDemo(id);
    const list = await testApi.diagnoses.list();
    renderAt(`/diagnosis/${list[0].diagnosis_id}`);
    expect(await screen.findByText(title)).toBeInTheDocument();
    expect(screen.getByText(/Числа сверены с расчётом/)).toBeInTheDocument();
  });

  it('агентство — P10: в списке отчётов для cash_gap decomposition_target с подписью отчёта Ч9 (v1.2.5)', async () => {
    await loginDemo('agency');
    renderAt('/diagnosis');
    expect(await screen.findByText(/^Движение денег: отклонение от ожидаемого: −30,9\sмлн\s₸$/)).toBeInTheDocument();
    expect(screen.queryByText(/^Изменение: −25,0/)).toBeNull();
  });

  it('кофейня — P10: для остальных типов в списке — изменение headline', async () => {
    await loginDemo('coffee');
    renderAt('/diagnosis');
    expect(await screen.findByText(/^Изменение: −2,2\sмлн\s₸ \(−16,2\s%\)$/)).toBeInTheDocument();
  });

  it('агентство: ось «Ключевые ресурсы» при отрицательном остатке — 0 (Ч17)', async () => {
    await loginDemo('agency');
    const latest = await testApi.wheel.latest();
    expect(latest.axes.find((a) => a.block === 'key_resources')!.data_score).toBe(0);
  });
});
