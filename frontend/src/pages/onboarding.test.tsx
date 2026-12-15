/**
 * Страницы первичной настройки и профиля на мок-API v1.2.3: маршруты, анкета (PUT /profile/answers, R13),
 * карточка (CardProposal → PUT /profile/card), P12 (80/40 знаков, currency_locked), P13 (версии).
 */
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { QUESTIONS } from '../contracts/questionnaire';
import { resetDb } from '../mocks/db';
import { setScenario } from '../mocks/scenario';
import { contractViolations } from '../mocks/server';
import { FULL_ANSWERS, loginDemo, renderAt, testApi, userWithCompany } from '../test/render';

beforeEach(() => {
  resetDb();
  setScenario('normal');
  contractViolations.length = 0;
});

// Все ответы мок-API в сценариях страниц проходят схемы v1.2.3.
afterEach(() => expect(contractViolations).toEqual([]));

describe('маршруты первичной настройки', () => {
  it('без входа ведёт на P01; восстановления пароля нет (вне MVP)', async () => {
    const r = renderAt('/dashboard');
    await screen.findByRole('button', { name: 'Войти' });
    expect(r.state.location.pathname).toBe('/login');
    expect(screen.queryByText(/Забыли пароль/)).toBeNull();
  });

  it('регистрация → создание компании (до 80 и 40 знаков) → анкета', async () => {
    const user = userEvent.setup();
    const r = renderAt('/login');
    await user.click(await screen.findByRole('tab', { name: /Регистрация/ }));
    await user.type(screen.getByLabelText('Электронная почта'), 'new@pulse.test');
    await user.type(screen.getByLabelText('Пароль'), 'test-pass-123');
    await user.type(screen.getByLabelText('Повторите пароль'), 'test-pass-123');
    await user.click(screen.getByRole('button', { name: /Создать аккаунт/ }));
    await screen.findByText('Расскажите о компании');
    expect(r.state.location.pathname).toBe('/onboarding/company');
    expect(screen.getByLabelText('Название компании')).toHaveAttribute('maxLength', '80');
    expect(screen.getByLabelText('Отрасль')).toHaveAttribute('maxLength', '40');

    await user.click(screen.getByRole('button', { name: /Продолжить к анкете/ }));
    expect(await screen.findByText('Введите название.')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Название компании'), 'Фирма');
    await user.type(screen.getByLabelText('Отрасль'), 'ИТ');
    await user.selectOptions(screen.getByLabelText('Валюта учёта'), 'USD');
    await user.click(screen.getByRole('button', { name: /Продолжить к анкете/ }));
    await screen.findByText('Кто ваши клиенты?');
    expect(r.state.location.pathname).toBe('/onboarding/questionnaire');
    expect((await testApi.company.get()).timezone).toBe('Asia/Almaty');
  });

  it('с незавершённым профилем основное приложение недоступно', async () => {
    await userWithCompany();
    const r = renderAt('/settings/profile');
    await screen.findByText('Кто ваши клиенты?');
    expect(r.state.location.pathname).toBe('/onboarding/questionnaire');
  });
});

describe('P03 анкета', () => {
  it('ограничивает выбор тремя вариантами; ответ уходит в незавершённую версию 1 (R13)', async () => {
    await userWithCompany();
    const user = userEvent.setup();
    renderAt('/onboarding/questionnaire?step=2');
    await screen.findByText('Почему клиенты выбирают вас?');
    for (const name of ['Цена', 'Качество', 'Скорость']) await user.click(screen.getByRole('checkbox', { name: new RegExp(name) }));
    expect(screen.getByRole('checkbox', { name: /Сервис/ })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Далее' }));
    await screen.findByText('Где клиенты вас находят и покупают?');
    const p = await testApi.profile.get();
    expect(p).toMatchObject({ version: 1, is_complete: false });
    expect(p.answers.q02_value_drivers).toEqual(['price', 'quality', 'speed']);
  });

  it('«Далее» без выбора — ошибка; «Затрудняюсь» сохраняет null', async () => {
    await userWithCompany();
    const user = userEvent.setup();
    renderAt('/onboarding/questionnaire');
    await screen.findByText('Кто ваши клиенты?');
    await user.click(screen.getByRole('button', { name: 'Далее' }));
    expect(await screen.findByText('Выберите один из вариантов.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Затрудняюсь ответить/ }));
    await screen.findByText('Почему клиенты выбирают вас?');
    const p = await testApi.profile.get();
    expect('q01_customer_type' in p.answers && p.answers.q01_customer_type === null).toBe(true);
  });

  it('продолжает с первого неотвеченного вопроса', async () => {
    await userWithCompany();
    await testApi.profile.putAnswers({ answers: { q01_customer_type: 'b2c', q02_value_drivers: null, q03_channels: ['site'] } });
    renderAt('/onboarding/questionnaire');
    expect(await screen.findByText('Как клиенты покупают?')).toBeInTheDocument();
  });
});

describe('P04 карточка', () => {
  it('CardProposal → PUT /profile/card: новая версия и переход на колесо (P09), а не в P13', async () => {
    await userWithCompany();
    await testApi.profile.putAnswers({ answers: { ...FULL_ANSWERS } as never });
    const user = userEvent.setup();
    const r = renderAt('/onboarding/card');
    const confirm = await screen.findByRole('button', { name: /Подтвердить и перейти к колесу/ });
    await waitFor(() => expect(confirm).toBeEnabled());
    expect(screen.getByText('Подготовлено ИИ')).toBeInTheDocument();
    await user.click(confirm);
    await waitFor(() => expect(r.state.location.pathname).toBe('/wheel'));
    const p = await testApi.profile.get();
    expect(p.version).toBe(2);
    expect(p.card_text.length).toBeGreaterThan(0);
    expect(await screen.findByText(/Предварительная оценка/)).toBeInTheDocument();
  });

  it('модель недоступна — шаблонная карточка, не ошибка', async () => {
    await userWithCompany();
    await testApi.profile.putAnswers({ answers: { ...FULL_ANSWERS } as never });
    setScenario('llm_down');
    renderAt('/onboarding/card');
    expect(await screen.findByText('Карточка собрана по шаблону')).toBeInTheDocument();
    expect(screen.getByText('Шаблонный текст')).toBeInTheDocument();
  });

  it('текст длиннее 800 знаков нельзя подтвердить', async () => {
    await userWithCompany();
    await testApi.profile.putAnswers({ answers: { ...FULL_ANSWERS } as never });
    const user = userEvent.setup();
    renderAt('/onboarding/card');
    await user.click(await screen.findByRole('button', { name: 'Редактировать' }));
    const area = screen.getByLabelText('Текст карточки бизнеса');
    await user.clear(area);
    await user.click(area);
    await user.paste('а'.repeat(801));
    expect(screen.getByText(/Сократите текст на 1 зн/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Подтвердить/ })).toBeDisabled();
  });
});

describe('P12 и P13 (демо-компания)', () => {
  beforeEach(async () => {
    await loginDemo('coffee');
  });

  it('P13: 9 блоков, правка ответа сохраняется новой версией, архивную версию можно открыть', async () => {
    const user = userEvent.setup();
    renderAt('/settings/profile');
    await screen.findByText('Ответы анкеты');
    for (const q of QUESTIONS) expect(screen.getAllByText(q.blockName).length).toBeGreaterThan(0);
    expect(screen.getByText('Версия 1', { selector: 'span' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Изменить: Ключевые партнёры' }));
    await user.click(screen.getByRole('radio', { name: /Не зависим/ }));
    await user.click(screen.getByRole('button', { name: 'Применить' }));
    expect(screen.getByText('Ответы изменены')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Сохранить новую версию/ }));
    expect(await screen.findByText('Сохранена версия 2')).toBeInTheDocument();
    expect((await testApi.profile.get()).answers.q08_supplier_dependency).toBe('none');

    await user.click((await screen.findAllByRole('button', { name: 'Показать ответы и карточку' }))[0]);
    expect(await screen.findAllByText(/Ключевые партнёры:/)).not.toHaveLength(0);
  });

  it('P12: валюта заблокирована после загрузки данных, остаток требует дату', async () => {
    const user = userEvent.setup();
    renderAt('/settings/company');
    await waitFor(() => expect(screen.getByLabelText('Валюта учёта')).toBeDisabled());
    expect(screen.getByText(/сменить её нельзя/)).toBeInTheDocument();
    const date = await screen.findByLabelText('Дата остатка');
    await user.clear(date);
    await user.click(screen.getByRole('button', { name: 'Сохранить' }));
    expect(await screen.findByText('Укажите дату, на которую известен остаток.')).toBeInTheDocument();
    await expect(testApi.company.update({ currency: 'USD' })).rejects.toMatchObject({ code: 'currency_locked' });
  });

  it('ошибка сервера даёт понятное сообщение и кнопку повтора', async () => {
    setScenario('error');
    renderAt('/settings/profile');
    await screen.findByText('Ответы анкеты');
    expect(await screen.findByText('Сервер временно недоступен. Повторите попытку.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Повторить' })).toBeInTheDocument();
  });
});
