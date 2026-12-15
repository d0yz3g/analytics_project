"""Проверка контрактов v1.2.6.
Запуск: python3 tests/test_contracts.py  (из папки contracts)  или  pytest tests/test_contracts.py
1) каждая схема корректна по метасхеме 2020-12;
2) примеры из examples/ проходят свою схему;
3) заведомо неверные данные отвергаются;
4) перечисления и ограничения в схемах совпадают со schema.sql;
5) файлы examples/ проходят свои схемы, примеры Diagnosis выполняют правила R3-R5, R17 (R4 по decomposition_target);
6) реестр гипотез: коды из примеров и из impact_rules.json Ч5 есть в реестре, text_ru гипотез в примерах Diagnosis = text_ru реестра после подстановки {member};
7) row_hash по R11 совпадает с векторами tests/row_hash_vectors.json;
8) реестр драйверов: коды из примеров WheelSnapshot есть в registries/drivers.json, ось и metric совпадают;
9) реестр ТРИЗ-пар и согласованность примера TrizHypothesis (R8); таблица forecast хранит тело Forecast.
"""
import glob, json, os, re, sys
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASE = 'https://mbiz.local/contracts/v1/'
SQL_PATH = os.environ.get('SCHEMA_SQL', os.path.join(ROOT, 'schema.sql'))

SCHEMAS = {}
REG = Registry()
for p in sorted(glob.glob(ROOT + '/*.schema.json')):
    s = json.load(open(p, encoding='utf-8'))
    SCHEMAS[os.path.basename(p)[:-12]] = s
    REG = REG.with_resource(s['$id'], Resource.from_contents(s, default_specification=DRAFT202012))

def validator(name):
    """name: 'sale_row' или 'api_requests#RegisterRequest'"""
    if '#' in name:
        f, d = name.split('#')
        schema = {'$schema': 'https://json-schema.org/draft/2020-12/schema', '$id': BASE + '_wrap_' + d,
                  '$ref': f'{BASE}{f}.schema.json#/$defs/{d}'}
    else:
        schema = SCHEMAS[name]
    return Draft202012Validator(schema, registry=REG, format_checker=FormatChecker())

def errors(name, inst):
    return [e.message[:140] for e in validator(name).iter_errors(inst)]

U = ['11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222',
     '33333333-3333-4333-8333-333333333333']
TS = '2026-03-31T10:00:00Z'
ANS = {'q01_customer_type': 'b2c', 'q02_value_drivers': ['quality', 'uniqueness'], 'q03_channels': ['offline', 'social'],
       'q04_relationship': 'repeat', 'q05_revenue_model': ['sale'], 'q06_key_resources': ['staff', 'capital'],
       'q07_core_activity': 'production', 'q08_supplier_dependency': 'several',
       'q09_top_costs': ['purchase', 'payroll', 'rent']}

DRIVERS = {d['code']: d for d in json.load(open(ROOT + '/registries/drivers.json', encoding='utf-8'))['items']}

def driver(block, source):
    if source == 'profile':
        return {'code': f'd_{block}_profile', 'text_ru': 'По анкете: ответ владельца', 'effect': 'up', 'metric': None, 'value': None}
    d = next(x for x in DRIVERS.values() if x['block'] == block and x['kind'] == 'data')
    return {'code': d['code'], 'text_ru': d['template_ru'].replace('{value}', '18,0'), 'effect': 'down',
            'metric': d['metric'], 'value': 18.0}

def axis(block, score=6.5, source='data', data=True, prof=False, mismatch=None, drivers=None, none_reason=None):
    a = {'block': block, 'score': score if source != 'none' else None, 'source': source,
         'data_score': score if source in ('data', 'both') else None,
         'profile_score': score if source in ('profile', 'both') else None,
         'drivers': drivers if drivers is not None else [driver(block, 'profile' if source == 'profile' else 'data')],
         'mismatch': mismatch}
    if none_reason is not None or source == 'none':
        a['none_reason_ru'] = none_reason or 'Недостаточно данных: нет себестоимости за 13 месяцев'
    return a
BLOCKS = ['customer_segments', 'value_propositions', 'channels', 'customer_relationships', 'revenue_streams',
          'key_resources', 'key_activities', 'key_partners', 'cost_structure']
def wheel_full():
    axes = [axis(b) for b in BLOCKS]
    axes[2] = axis('channels', 4.0, 'both', mismatch={'profile_says': 'Продаёте через три канала', 'data_says': '92 % выручки даёт один канал'})
    axes[6] = axis('key_activities', None, 'none', drivers=[])
    axes[7] = axis('key_partners', 5.0, 'profile')
    return {'snapshot_id': U[0], 'company_id': U[1], 'period': '2026-03', 'kind': 'full', 'profile_version': 1, 'axes': axes, 'created_at': TS}
def wheel_prelim():
    axes = [axis(b, 5.0, 'profile') if b != 'key_activities' else axis(b, None, 'none', drivers=[]) for b in BLOCKS]
    return {'snapshot_id': U[0], 'company_id': U[1], 'period': None, 'kind': 'preliminary', 'profile_version': 1, 'axes': axes, 'created_at': TS}

def diag():
    return {'diagnosis_id': U[0], 'problem_type': 'sales_drop', 'period': '2026-03', 'baseline_period': '2026-02',
            'baseline_kind': 'prev_period', 'trigger': 'manual', 'anomaly_id': None, 'profile_version': 1,
            'headline': {'metric': 'revenue', 'change_abs': -420000, 'change_pct': -17.5},
            'decomposition': [{'factor': 'volume', 'contribution_abs': -300000, 'contribution_pct': 71.43},
                              {'factor': 'avg_check', 'contribution_abs': -90000, 'contribution_pct': 21.43},
                              {'factor': 'mix', 'contribution_abs': -30000, 'contribution_pct': 7.14}],
            'decomposition_target': -420000,
            'hot_spots': [{'dimension': 'product', 'member': 'Торт «Наполеон»', 'contribution_abs': -210000, 'share_pct': 50.0, 'measure': 'revenue'}],
            'hypotheses': [{'code': 'h_sales_drop_price_increase_before_drop', 'text_ru': 'Возможно, покупатели отреагировали на повышение цен.',
                            'evidence': ['Средний чек вырос на 9 %', 'Количество продаж упало на 14 %'], 'confidence': 'medium'}],
            'data_quality': {'rows_used': 5230, 'rows_dropped': 12, 'notes': []},
            'assessment': {'status': 'confirmed', 'severity': 'medium', 'headline_value': 2100000, 'headline_baseline_value': 2520000,
                           'expected': {'expected': 2480000, 'sigma': 0.05, 'z': -3.3, 'method': 'seasonal', 'scale': 'log', 'dev_abs': -380000, 'dev_pct': -15.32},
                           'profile_dimensions': ['customer'],
                           'hot_spots_detail': [{'dimension': 'product', 'member': 'Торт «Наполеон»', 'value': 390000, 'baseline_value': 600000}]},
            'summary_ru': 'Выручка снизилась на 17,5 %, главным образом из-за меньшего числа продаж.',
            'llm_used_fallback': True, 'llm_numbers_verified': True, 'created_at': TS}

VALID = {
 'company': {'company_id': U[0], 'name': 'Сладкий день', 'industry': 'Кондитерская', 'currency': 'KZT',
             'timezone': 'Asia/Almaty', 'opening_balance': 1500000, 'opening_balance_date': '2025-01-01'},
 'user': {'user_id': U[0], 'email': 'owner@example.com', 'created_at': TS, 'has_company': True},
 'business_profile': {'company_id': U[0], 'name': 'Сладкий день', 'industry': 'Кондитерская', 'currency': 'KZT',
                      'answers': ANS, 'card_text': 'Клиенты: частные лица. Выбирают за качество.', 'card_source': 'template',
                      'version': 1, 'updated_at': TS, 'is_complete': True},
 'sale_row': {'date': '2026-03-14', 'product': 'Торт «Наполеон»', 'quantity': 2, 'amount': 9000,
              'customer': 'Иванова А.', 'channel': 'social', 'unit_cost': 2100, 'order_id': 'ЧЕК-00125'},
 'money_row': {'date': '2026-03-05', 'amount': 120000, 'direction': 'out', 'category': 'Аренда', 'counterparty': 'ИП Сидоров', 'cost_class': 'opex'},
 'indicator': {'key': 'revenue', 'period': '2026-03', 'value': 2100000, 'prev_value': 2520000, 'change_abs': -420000,
               'change_pct': -16.67, 'yoy_value': None, 'yoy_change_pct': None, 'period_complete': True},
 'anomaly': {'indicator_key': 'revenue', 'period': '2026-03', 'direction': 'down', 'severity': 'high',
             'expected_low': 2300000, 'expected_high': 2800000, 'actual': 2100000, 'expected': 2520000,
             'anomaly_id': U[0], 'detected_at': TS, 'seen_at': None},
 'forecast': {'key': 'revenue', 'base_period': '2026-03', 'method': 'holt_winters', 'interval_level': 0.8, 'history_months': 30,
              'points': [{'period': '2026-04', 'value': 2200000, 'low': 1900000, 'high': 2500000}],
              'backtest': {'method': 'holt_winters', 'mae': 180000, 'mae_naive': 260000, 'smape': 7.9}, 'beats_naive': True},
 'diagnosis': diag(),
 'wheel_snapshot': wheel_full(),
 'triz_hypothesis': {'id': U[0], 'snapshot_id': U[1], 'pair_code': 'p_value_vs_cost',
                     'axes': ['value_propositions', 'cost_structure'],
                     'contradiction_ru': 'Сильное предложение при слабой структуре издержек',
                     'principles': [{'number': 2, 'name_ru': 'Вынесение'}, {'number': 10, 'name_ru': 'Предварительное действие'}],
                     'idea_ru': 'Вынести часть работ на подрядчика', 'check_ru': 'Сравнить маржу до и после',
                     'confidence': 'low', 'llm_used_fallback': True, 'llm_numbers_verified': True, 'created_at': TS},
 'llm_text_request': {'task': 'report', 'facts': {'problem_type': 'sales_drop', 'period': '2026-03', 'change_pct': -17.5, 'currency': 'KZT',
                      'top': [{'member': 'Товар A', 'share_pct': 50}, {'member': 'Клиент B', 'share_pct': 12.5}]},
                      'profile_card': 'Клиенты: частные лица. Выбирают за качество.', 'language': 'ru'},
 'llm_text_result': {'text_ru': 'Выручка снизилась на 17,5 %.', 'used_fallback': False, 'numbers_verified': True},
 'column_mapping': {'kind': 'money', 'mapping': {'date': 'Дата', 'amount': 'Сумма', 'direction': 'Тип', 'category': 'Статья'}, 'header_row': 3,
                    'date_format': '%d.%m.%Y', 'decimal_separator': ',', 'direction_values': {'in': ['Приход'], 'out': ['Расход']}},
 'upload_report': {'upload_id': U[0], 'kind': 'sales', 'filename': 'sales_2026.xlsx', 'status': 'done',
                   'column_mapping': {'kind': 'sales', 'mapping': {'date': 'Дата', 'product': 'Товар', 'quantity': 'Кол-во', 'amount': 'Сумма'}},
                   'rows_total': 100, 'rows_loaded': 97, 'rows_dropped': 3,
                   'issues': [{'code': 'bad_date', 'severity': 'error', 'column': 'Дата', 'count': 3, 'example_rows': [5, 17, 40],
                               'message_ru': 'Не удалось прочитать дату в 3 строках'}],
                   'period_from': '2025-04', 'period_to': '2026-03', 'error_message_ru': None, 'created_at': TS, 'finished_at': TS,
                   'summary_ru': 'Загружено 97 строк из 100, 3 строки отброшены.', 'exact_duplicate_rows': 0},
 'upload_preview': {'sheets': ['Лист1'], 'sheet': 'Лист1', 'columns': ['Дата', 'Товар'], 'sample_rows': [['14.03.2026', 'Торт']],
                    'rows_estimate': 100, 'suggested_mapping': None},
 'category_map_entry': {'direction': 'out', 'category': 'Аренда', 'cost_class': 'opex', 'is_default': False},
 'data_coverage': {'sales': {'rows': 5230, 'period_from': '2025-04', 'period_to': '2026-03'}, 'money': None,
                   'history_months': 12, 'seasonality_available': True, 'has_opening_balance': True},
 'indicator_registry_item': {'key': 'revenue', 'module': 'finance', 'name_ru': 'Выручка', 'unit': 'money', 'better': 'up',
                             'formula_ru': 'Σ SaleRow.amount за месяц (возвраты с минусом).'},
 'report': json.load(open(ROOT + '/examples/report.example.json', encoding='utf-8')),
 'api_error': {'error': {'code': 'profile_incomplete', 'message_ru': 'Сначала ответьте на все вопросы анкеты'}},
}
def mut(base, **kw):
    d = json.loads(json.dumps(base)); d.update(kw); return d
def deep(base, path, value):
    d = json.loads(json.dumps(base)); cur = d
    for k in path[:-1]: cur = cur[k]
    cur[path[-1]] = value; return d
def without(base, key):
    d = json.loads(json.dumps(base)); d.pop(key); return d

EXTRA_VALID = {  # дополнительные допустимые варианты
 'business_profile': [{'company_id': U[0], 'name': 'X', 'industry': 'Y', 'currency': 'RUB', 'answers': {'q01_customer_type': 'b2b', 'q02_value_drivers': None},
                       'card_text': '', 'card_source': 'template', 'version': 1, 'updated_at': TS, 'is_complete': False}],
 'money_row': [{'date': '2026-03-05', 'amount': 5.5, 'direction': 'in', 'category': 'Продажи', 'cost_class': 'revenue'}],
 'sale_row': [{'date': '2026-03-14', 'product': 'Возврат', 'quantity': -1, 'amount': -4500}],
 'diagnosis': [{**diag(), 'summary_ru': None, 'llm_used_fallback': None, 'llm_numbers_verified': None, 'profile_version': None}],
 'api_error': [{'error': {'code': 'validation_error', 'message_ru': 'Название длиннее 80 знаков', 'details': {'field': 'name', 'max_length': 80}}},
               {'error': {'code': 'mapping_invalid', 'message_ru': 'Столбца «Сумма» нет в файле', 'details': {'field': 'mapping.amount'}}}],
 'api_requests#DiagnosisRequest': [{'problem_type': 'sales_drop', 'period': '2026-03'}],
 'company': [{'company_id': U[0], 'name': 'X', 'industry': 'Y', 'currency': 'USD', 'timezone': 'Asia/Almaty'},
             {'company_id': U[0], 'name': 'я' * 80, 'industry': 'о' * 40, 'currency': 'KZT', 'timezone': 'Asia/Almaty'}],
 'wheel_snapshot': [wheel_prelim(), {**wheel_full(), 'axes': [{k: v for k, v in a.items() if k != 'none_reason_ru'} for a in wheel_full()['axes']]},
                    deep(wheel_full(), ['axes', 6, 'none_reason_ru'], None),
                    deep(wheel_full(), ['axes', 0, 'drivers'], [{'code': 'd_customer_segments_top_customer_share', 'text_ru': 'Крупнейший клиент дал 18 % выручки', 'effect': 'down'}])],
 'column_mapping': [
   {'kind': 'money', 'mapping': {'date': 'Дата', 'amount_in': 'Приход', 'amount_out': 'Расход', 'counterparty': 'Контрагент'}},
   {'kind': 'money', 'mapping': {'date': 'Дата', 'amount': 'Сумма', 'category': 'Статья', 'currency': 'Валюта'}, 'direction_from_sign': True},
   {'kind': 'money', 'mapping': {'date': 'Дата', 'amount': 'Сумма', 'direction': 'Тип'}, 'direction_from_sign': False,
    'direction_values': {'in': ['Приход'], 'out': ['Расход']}},
   {'kind': 'sales', 'mapping': {'date': 'Дата', 'product': 'Услуга', 'amount': 'Сумма'}},
   {'kind': 'sales', 'mapping': {'date': 'Дата', 'product': 'Товар', 'quantity': 'Кол-во', 'unit_price': 'Цена', 'currency': 'Валюта'}},
   {'kind': 'sales', 'mapping': {'date': 'Дата', 'product': 'Товар', 'quantity': 'Кол-во', 'amount': 'Сумма', 'unit_price': 'Цена'}}],
 'anomaly': [without(VALID['anomaly'], 'expected')],
 'llm_text_request': [{'task': 'card', 'facts': {'currency': c, 'q01_customer_type': 'b2c', 'q03_channels': ['offline', 'partners']},
                       'profile_card': '', 'language': 'ru'} for c in ('KZT', 'RUB', 'USD', 'EUR')],
 'forecast': [{**VALID['forecast'], 'key': 'cash_balance', 'method': 'derived:seasonal_adj',
               'backtest': {**VALID['forecast']['backtest'], 'method': 'derived:seasonal_adj'}},
              without(without(VALID['forecast'], 'backtest'), 'beats_naive')],
 'upload_report': [{**VALID['upload_report'], 'kind': None, 'status': 'failed', 'rows_loaded': 0, 'rows_dropped': 0, 'rows_total': 0, 'issues': [],
                    'column_mapping': None, 'period_from': None, 'period_to': None, 'error_message_ru': 'Файл не читается как таблица'},
                   {**VALID['upload_report'], 'kind': None, 'upload_id': None, 'status': 'needs_mapping', 'rows_total': 0, 'rows_loaded': 0,
                    'rows_dropped': 0, 'issues': [], 'column_mapping': None, 'period_from': None, 'period_to': None, 'finished_at': None},
                   {**VALID['upload_report'], 'status': 'failed', 'rows_loaded': 0, 'rows_dropped': 0,
                    'issues': [{'code': 'too_many_dropped', 'severity': 'error', 'column': None, 'count': 61, 'example_rows': [],
                                'message_ru': 'Отброшено больше половины строк: проверьте выбор столбцов'},
                               {'code': 'ambiguous_number', 'severity': 'warning', 'column': 'Сумма', 'count': 2, 'example_rows': [4, 9],
                                'message_ru': 'Число «1,234» понято как 1.234'}],
                    'error_message_ru': 'Файл не загружен: отброшено больше половины строк'},
                   {**VALID['upload_report'], 'upload_id': None, 'status': 'needs_mapping', 'rows_total': 0, 'rows_loaded': 0,
                    'rows_dropped': 0, 'issues': [], 'period_from': None, 'period_to': None, 'finished_at': None},
                   {**VALID['upload_report'], 'kind': 'money', 'column_mapping': VALID['column_mapping'],
                    'issues': [{'code': 'unmapped_categories', 'severity': 'warning', 'column': 'Статья', 'count': 4,
                                'example_rows': [3], 'message_ru': 'Статья «Комиссия банка» без класса: поставлен opex'},
                               {'code': 'duplicate_existing', 'severity': 'info', 'column': None, 'count': 2,
                                'example_rows': [], 'message_ru': '2 строки уже были загружены раньше'}],
                    'unmapped_categories': [{'direction': 'out', 'category': 'Комиссия банка', 'rows': 4, 'suggested_cost_class': 'opex'}]}],
}
EXTRA_VALID['diagnosis'] += [
  {**diag(), 'assessment': None},
  {**diag(), 'assessment': {**diag()['assessment'], 'status': 'insufficient_history', 'severity': None, 'expected': None}},
  {**diag(), 'assessment': {**diag()['assessment'], 'status': 'expected_change', 'severity': None,
                            'expected': {**diag()['assessment']['expected'], 'method': 'activity:drift', 'sigma': None, 'z': None}}}]
API_VALID = {
 'api_requests#RegisterRequest': {'email': 'a@b.kz', 'password': '12345678'},
 'api_requests#CompanyCreate': {'name': 'я' * 80, 'industry': 'о' * 40, 'currency': 'KZT'},
 'api_requests#CompanyUpdate': {'name': 'Новое имя'},
 'api_requests#ProfileAnswersUpdate': {'answers': {'q01_customer_type': 'both'}},
 'api_requests#ProfileCardUpdate': {'card_text': 'Текст карточки', 'card_source': 'user'},
 'api_requests#CategoryMapUpdate': {'entries': [VALID['category_map_entry']]},
 'api_requests#DiagnosisRequest': {'problem_type': 'cash_gap', 'period': '2026-03', 'anomaly_id': U[2]},
 'api_summaries#ProfileVersionSummary': {'version': 2, 'card_source': 'user', 'is_complete': True, 'updated_at': TS},
 'api_summaries#CardProposal': {'card_text': 'Текст', 'card_source': 'llm'},
 'api_summaries#DiagnosisSummary': {'diagnosis_id': U[0], 'problem_type': 'sales_drop', 'period': '2026-03', 'baseline_kind': 'prev_period',
                                    'trigger': 'auto', 'headline': VALID['diagnosis']['headline'], 'decomposition_target': -420000, 'created_at': TS},
 'api_summaries#WheelSnapshotSummary': {'snapshot_id': U[0], 'kind': 'preliminary', 'period': None, 'created_at': TS},
}

W = VALID['wheel_snapshot']; WP = wheel_prelim()
# v1.2.5: сводка диагностики с decomposition_target и без него (VALID здесь уже собран полностью)
EXTRA_VALID['api_summaries#DiagnosisSummary'] = [
    {k: v for k, v in API_VALID['api_summaries#DiagnosisSummary'].items() if k != 'decomposition_target'},
    {**API_VALID['api_summaries#DiagnosisSummary'], 'problem_type': 'cash_gap', 'baseline_kind': 'same_period_last_year',
     'headline': {'metric': 'cash_balance', 'change_abs': -25048227.51, 'change_pct': -113.83},
     'decomposition_target': -30923215.4, 'status': 'confirmed'}]


INVALID = [  # (схема, данные, что проверяем)
 ('sale_row', mut(VALID['sale_row'], quantity=0), 'нулевое количество'),
 ('sale_row', mut(VALID['sale_row'], date='14.03.2026'), 'дата не ISO'),
 ('sale_row', mut(VALID['sale_row'], company_id=U[0]), 'лишнее поле'),
 ('sale_row', mut(VALID['sale_row'], unit_cost=-1), 'отрицательная себестоимость'),
 ('money_row', mut(VALID['money_row'], amount=-5), 'отрицательная сумма'),
 ('money_row', mut(VALID['money_row'], direction='in'), 'класс расхода у прихода'),
 ('money_row', mut(VALID['money_row'], cost_class='revenue'), 'класс прихода у расхода'),
 ('money_row', without(VALID['money_row'], 'cost_class'), 'нет cost_class'),
 ('indicator', mut(VALID['indicator'], key='foo'), 'ключ вне реестра'),
 ('indicator', mut(VALID['indicator'], period='2026-13'), 'месяц 13'),
 ('indicator', without(VALID['indicator'], 'yoy_value'), 'нет yoy_value'),
 ('anomaly', mut(VALID['anomaly'], severity='critical'), 'severity вне списка'),
 ('forecast', mut(VALID['forecast'], method='prophet'), 'метод вне списка'),
 ('forecast', mut(VALID['forecast'], method='ets'), 'метод v1.0 ets снят'),
 ('forecast', mut(VALID['forecast'], method='derived:prophet'), 'derived с неизвестным методом'),
 ('forecast', without(VALID['forecast'], 'backtest'), 'beats_naive без backtest'),
 ('forecast', deep(VALID['forecast'], ['backtest', 'smape'], 250), 'sMAPE больше 200'),
 ('forecast', deep(VALID['forecast'], ['backtest', 'mae'], -1), 'отрицательная MAE'),
 ('indicator', without(VALID['indicator'], 'period_complete'), 'нет period_complete'),
 ('anomaly', mut(VALID['anomaly'], expected='2520000'), 'expected строкой'),
 ('sale_row', mut(VALID['sale_row'], order_id='x' * 101), 'order_id длиннее 100'),
 ('sale_row', mut(VALID['sale_row'], order_id=''), 'пустой order_id'),
 ('indicator_registry_item', without(VALID['indicator_registry_item'], 'formula_ru'), 'нет formula_ru'),
 ('diagnosis', without(VALID['diagnosis'], 'assessment'), 'нет assessment'),
 ('diagnosis', deep(VALID['diagnosis'], ['assessment', 'status'], 'maybe'), 'статус вне списка'),
 ('diagnosis', deep(VALID['diagnosis'], ['assessment', 'severity'], None), 'confirmed без severity'),
 ('diagnosis', deep(VALID['diagnosis'], ['assessment', 'expected'], None), 'confirmed без expected'),
 ('diagnosis', deep(VALID['diagnosis'], ['assessment', 'expected', 'method'], 'arima'), 'метод ожидания вне списка'),
 ('diagnosis', deep(VALID['diagnosis'], ['assessment', 'dimension_scores'], {}), 'внутреннее поле Ч8 в assessment'),
 ('diagnosis', deep(VALID['diagnosis'], ['assessment', 'expected', 'base'], 1), 'лишнее поле в expected'),
 ('diagnosis', deep(VALID['diagnosis'], ['assessment', 'hot_spots_detail', 0, 'lift'], 0.5), 'лишнее поле в hot_spots_detail'),
 ('diagnosis', deep(VALID['diagnosis'], ['assessment', 'profile_dimensions'], ['customer', 'customer']), 'повтор разреза профиля'),
 ('diagnosis', deep(VALID['diagnosis'], ['hot_spots', 0, 'measure'], 'unpaid'), 'measure unpaid в sales_drop'),
 ('diagnosis', deep(VALID['diagnosis'], ['hot_spots', 0], {k: v for k, v in VALID['diagnosis']['hot_spots'][0].items() if k != 'measure'}), 'hot_spot без measure'),
 ('diagnosis', deep(VALID['diagnosis'], ['decomposition', 0, 'factor'], 'tax'), 'фактор tax в sales_drop'),
 ('upload_report', mut(VALID['upload_report'], upload_id=None), 'done без upload_id'),
 ('upload_report', mut(VALID['upload_report'], status='needs_mapping', upload_id=None, rows_loaded=5), 'needs_mapping с загруженными строками'),
 ('upload_report', deep(VALID['upload_report'], ['issues', 0, 'code'], 'missing_value'), 'код v1.0 missing_value снят'),
 ('upload_report', deep(VALID['upload_report'], ['issues', 0, 'severity'], 'fatal'), 'severity вне списка'),
 ('upload_report', mut(VALID['upload_report'], unmapped_categories=[{'direction': 'out', 'category': 'X', 'rows': 1}]), 'unmapped_categories у продаж'),
 ('upload_report', mut(VALID['upload_report'], exact_duplicate_rows=-1), 'отрицательное число дублей'),
 ('report', mut(VALID['report'], schema_version='0.1'), 'версия отчёта 0.1'),
 ('diagnosis', without(VALID['diagnosis'], 'decomposition_target'), 'нет decomposition_target'),
 ('diagnosis', mut(VALID['diagnosis'], decomposition_target=None), 'decomposition_target = null'),
 ('diagnosis', deep(VALID['diagnosis'], ['assessment', 'expected'], {k: v for k, v in VALID['diagnosis']['assessment']['expected'].items() if k != 'scale'}), 'expected без scale'),
 ('diagnosis', deep(VALID['diagnosis'], ['assessment', 'expected', 'scale'], 'linear'), 'scale вне списка'),
 ('indicator_registry_item', without(VALID['indicator_registry_item'], 'better'), 'нет better'),
 ('indicator_registry_item', mut(VALID['indicator_registry_item'], better='neutral'), 'better вне списка'),
 ('column_mapping', mut(VALID['column_mapping'], header_row=0), 'header_row = 0'),
 ('column_mapping', mut(VALID['column_mapping'], header_row='3'), 'header_row строкой'),
 ('column_mapping', mut(VALID['column_mapping'], value_map={}), 'поле Ч6 value_map не входит в контракт'),
 ('column_mapping', {'kind': 'money', 'mapping': {'date': 'A', 'amount': 'B', 'direction': 'C', 'amount_in': 'D', 'amount_out': 'E'}}, 'направление двумя способами сразу'),
 ('column_mapping', {'kind': 'money', 'mapping': {'date': 'A', 'amount_in': 'D'}}, 'только столбец «Приход»'),
 ('column_mapping', {'kind': 'money', 'mapping': {'date': 'A', 'amount_in': 'D', 'amount_out': 'E'}, 'direction_values': {'in': ['x'], 'out': ['y']}}, 'direction_values при двух столбцах'),
 ('column_mapping', {'kind': 'money', 'mapping': {'date': 'A', 'amount': 'B', 'direction': 'C'}, 'direction_from_sign': True}, 'знак суммы и столбец направления'),
 ('column_mapping', {'kind': 'money', 'mapping': {'date': 'A', 'amount': 'B'}, 'direction_from_sign': True, 'direction_values': {'in': ['x'], 'out': ['y']}}, 'знак суммы и direction_values'),
 ('column_mapping', {'kind': 'money', 'mapping': {'date': 'A', 'amount': 'B'}, 'direction_from_sign': 'да'}, 'direction_from_sign строкой'),
 ('column_mapping', {'kind': 'money', 'mapping': {'amount': 'B', 'direction': 'C'}}, 'деньги без даты'),
 ('column_mapping', {'kind': 'sales', 'mapping': {'date': 'A', 'product': 'B', 'quantity': 'C', 'amount': 'D'}, 'direction_from_sign': True}, 'direction_from_sign у продаж'),
 ('column_mapping', {'kind': 'sales', 'mapping': {'date': 'A', 'quantity': 'C', 'amount': 'D'}}, 'продажи без товара'),
 ('column_mapping', {'kind': 'sales', 'mapping': {'date': 'A', 'product': 'B', 'amount_in': 'D'}}, 'amount_in у продаж'),
 ('column_mapping', {'kind': 'money', 'mapping': {'date': 'A', 'amount': 'B', 'direction': 'C', 'unit_price': 'P'}}, 'unit_price у денег'),
 ('wheel_snapshot', deep(W, ['axes', 0, 'none_reason_ru'], 'Недостаточно данных'), 'none_reason_ru при source = data'),
 ('wheel_snapshot', deep(W, ['axes', 6, 'none_reason_ru'], ''), 'пустая none_reason_ru'),
 ('wheel_snapshot', deep(W, ['axes', 0, 'drivers', 0, 'value'], '18,0'), 'value драйвера строкой'),
 ('wheel_snapshot', deep(W, ['axes', 0, 'drivers', 0, 'metric'], 'Top_Share'), 'metric не в snake_case'),
 ('company', mut(VALID['company'], name='я' * 81), 'название длиннее 80'),
 ('company', mut(VALID['company'], industry='о' * 41), 'отрасль длиннее 40'),
 ('business_profile', mut(VALID['business_profile'], name='я' * 81), 'название в профиле длиннее 80'),
 ('business_profile', mut(VALID['business_profile'], industry='о' * 41), 'отрасль в профиле длиннее 40'),
 ('api_requests#CompanyCreate', {'name': 'я' * 81, 'industry': 'Y', 'currency': 'KZT'}, 'создание компании: название длиннее 80'),
 ('api_requests#CompanyUpdate', {'industry': 'о' * 41}, 'изменение компании: отрасль длиннее 40'),
 ('upload_report', mut(VALID['upload_report'], kind=None), 'done без kind'),
 ('upload_report', mut(VALID['upload_report'], status='processing', kind=None, finished_at=None), 'processing без kind'),
 ('upload_report', mut(VALID['upload_report'], encoding='cp1251'), 'encoding не входит в UploadReport'),
 ('upload_report', deep(VALID['upload_report'], ['issues', 0, 'code'], 'drop_empty_product'), 'код с приставкой drop_'),
 ('report', deep(VALID['report'], ['trace', 0, 'source'], 'facts.R1'), 'факт не из diagnosis или assessment'),
 ('report', mut(VALID['report'], summary_ru='я' * 801), 'главный вывод длиннее 800'),
 ('report', mut(VALID['report'], currency='GBP'), 'валюта вне списка'),
 ('company', without(VALID['company'], 'opening_balance_date'), 'остаток без даты'),
 ('company', mut(VALID['company'], currency='GBP'), 'валюта вне списка'),
 ('business_profile', deep(VALID['business_profile'], ['answers', 'q02_value_drivers'], ['price', 'quality', 'speed', 'custom']), 'четыре ответа вместо трёх'),
 ('business_profile', deep(VALID['business_profile'], ['answers', 'q01_customer_type'], 'x'), 'неизвестный код'),
 ('business_profile', deep(VALID['business_profile'], ['answers', 'q02_value_drivers'], []), 'пустой массив вместо null'),
 ('business_profile', deep(VALID['business_profile'], ['answers', 'q10_other'], 'x'), 'лишний вопрос'),
 ('business_profile', mut(VALID['business_profile'], is_complete=False), 'все ответы есть, но is_complete=false'),
 ('business_profile', mut(VALID['business_profile'], answers={'q01_customer_type': 'b2c'}), 'is_complete=true при неполных ответах'),
 ('business_profile', mut(VALID['business_profile'], card_text='я' * 801), 'карточка длиннее 800'),
 ('diagnosis', deep(VALID['diagnosis'], ['decomposition', 0, 'factor'], 'cogs'), 'фактор cogs в sales_drop'),
 ('diagnosis', mut(VALID['diagnosis'], problem_type='profit_drop', headline={'metric': 'profit', 'change_abs': -1, 'change_pct': None},
                   decomposition=[{'factor': 'revenue', 'contribution_abs': -1, 'contribution_pct': 100}],
                   hypotheses=[]), 'measure revenue в profit_drop'),
 ('diagnosis', deep(VALID['diagnosis'], ['hypotheses', 0, 'code'], 'price_increase'), 'код гипотезы без префикса'),
 ('diagnosis', deep(VALID['diagnosis'], ['hypotheses', 0, 'evidence'], []), 'гипотеза без доводов'),
 ('diagnosis', deep(VALID['diagnosis'], ['hot_spots', 0, 'dimension'], 'region'), 'разрез вне списка'),
 ('diagnosis', mut(VALID['diagnosis'], summary_ru=None), 'нет текста, но флаги заполнены'),
 ('diagnosis', mut(VALID['diagnosis'], llm_used_fallback=None), 'есть текст, но флаг пуст'),
 ('diagnosis', deep(VALID['diagnosis'], ['headline', 'metric'], 'foo'), 'метрика вне реестра'),
 ('wheel_snapshot', mut(W, axes=W['axes'][:8]), 'восемь осей'),
 ('wheel_snapshot', deep(W, ['axes', 8, 'block'], 'channels'), 'повтор оси и пропуск другой'),
 ('wheel_snapshot', deep(W, ['axes', 0, 'profile_score'], 5.0), 'source=data, но задан profile_score'),
 ('wheel_snapshot', deep(W, ['axes', 0, 'data_score'], None), 'source=data без data_score'),
 ('wheel_snapshot', deep(deep(W, ['axes', 6, 'source'], 'none'), ['axes', 6, 'score'], 5), 'source=none с баллом'),
 ('wheel_snapshot', deep(W, ['axes', 6], axis('key_activities', 5.0, 'profile')), 'ось 7 по анкете'),
 ('wheel_snapshot', deep(W, ['axes', 0, 'score'], 11), 'балл больше 10'),
 ('wheel_snapshot', deep(W, ['axes', 0, 'mismatch'], {'profile_says': 'a', 'data_says': 'b'}), 'mismatch при source=data'),
 ('wheel_snapshot', deep(W, ['axes', 2, 'profile_score'], None), 'source=both без profile_score'),
 ('wheel_snapshot', mut(W, period=None), 'full без периода'),
 ('wheel_snapshot', mut(WP, period='2026-03'), 'preliminary с периодом'),
 ('wheel_snapshot', deep(WP, ['axes', 0], axis('customer_segments', 5.0, 'data')), 'preliminary с оценкой по данным'),
 ('triz_hypothesis', deep(VALID['triz_hypothesis'], ['axes'], ['channels', 'key_partners', 'cost_structure']), 'три оси'),
 ('triz_hypothesis', deep(VALID['triz_hypothesis'], ['principles', 0, 'number'], 41), 'приём номер 41'),
 ('triz_hypothesis', deep(VALID['triz_hypothesis'], ['principles'], []), 'нет приёмов'),
 ('triz_hypothesis', mut(VALID['triz_hypothesis'], confidence='high'), 'confidence high у ТРИЗ'),
 ('llm_text_request', deep(VALID['llm_text_request'], ['facts', 'note'], 'Продажи упали из-за Иванова'), 'свободный текст в facts'),
 ('llm_text_request', deep(VALID['llm_text_request'], ['facts', 'customer'], 'Иванов Иван'), 'настоящее имя в facts'),
 ('llm_text_request', deep(VALID['llm_text_request'], ['facts', 'Bad'], 1), 'ключ с заглавной'),
 ('llm_text_request', mut(VALID['llm_text_request'], language='en'), 'язык не ru'),
 ('llm_text_request', mut(VALID['llm_text_request'], task='chat'), 'неизвестная задача'),
 ('llm_text_request', deep(VALID['llm_text_request'], ['facts', 'currency'], 'GBP'), 'валюта вне списка'),
 ('llm_text_request', deep(VALID['llm_text_request'], ['facts', 'currency'], 'Kzt'), 'код валюты не в верхнем регистре'),
 ('llm_text_request', deep(VALID['llm_text_request'], ['facts', 'currency'], 'KZT '), 'код валюты с пробелом'),
 ('llm_text_request', deep(VALID['llm_text_request'], ['facts', 'currency'], '₸'), 'символ валюты вместо кода'),
 ('column_mapping', {'kind': 'sales', 'mapping': {'date': 'A', 'product': 'B', 'quantity': 'C'}}, 'нет amount'),
 ('column_mapping', {'kind': 'money', 'mapping': {'date': 'A', 'amount': 'B', 'category': 'D'}}, 'нет direction'),
 ('upload_report', mut(VALID['upload_report'], status='queued'), 'статус вне списка'),
 ('upload_report', deep(VALID['upload_report'], ['issues', 0, 'code'], 'weird'), 'код проблемы вне списка'),
 ('category_map_entry', mut(VALID['category_map_entry'], direction='in'), 'расходный класс у прихода'),
 ('api_error', {'error': {'code': 'teapot', 'message_ru': 'x'}}, 'код ошибки вне списка'),
 ('api_error', {'error': {'code': 'validation_error', 'message_ru': 'x', 'details': {'field': ''}}}, 'пустое details.field'),
 ('api_error', {'error': {'code': 'validation_error', 'message_ru': 'x', 'details': {'field': 3}}}, 'details.field числом'),
 ('api_requests#DiagnosisRequest', {'problem_type': 'sales_drop', 'period': '2026-03', 'anomaly_id': 'a1'}, 'anomaly_id не uuid'),
 ('api_requests#DiagnosisRequest', {'problem_type': 'sales_drop', 'period': '2026-03', 'anomaly_id': None}, 'anomaly_id = null'),
 ('api_summaries#DiagnosisSummary', mut(API_VALID['api_summaries#DiagnosisSummary'], decomposition_target='-420000'), 'decomposition_target строкой'),
 ('api_requests#RegisterRequest', {'email': 'a@b.kz', 'password': '123'}, 'короткий пароль'),
 ('api_requests#CompanyUpdate', {}, 'пустое изменение компании'),
 ('api_requests#ProfileAnswersUpdate', {'answers': {}}, 'пустое обновление ответов'),
 ('api_requests#DiagnosisRequest', {'problem_type': 'sales_drop'}, 'нет периода'),
]

def check_sql():
    sql = open(SQL_PATH, encoding='utf-8').read()
    def body(t):
        return re.search(rf'CREATE TABLE {t} \((.*?)\n\);', sql, re.S).group(1)
    def lst(text):
        return re.findall(r"'([^']+)'", text)
    def col_in(table, col):
        m = re.search(rf"{col}\s+\w+(?:\([^)]*\))?(?: NOT NULL)?(?: DEFAULT '[^']*')? CHECK \({col} IN \(([^)]*)\)\)", body(table))
        assert m, f'не найдено ограничение {table}.{col} в SQL'
        return lst(m.group(1))
    S = SCHEMAS; C = S['common']['$defs']
    pairs = [
      ('валюты', lst(re.search(r'CREATE DOMAIN currency_code.*?IN \(([^)]*)\)', sql, re.S).group(1)), C['currency']['enum']),
      ('блоки', lst(re.search(r'CREATE DOMAIN osterwalder_block.*?IN \((.*?)\)\);', sql, re.S).group(1)), C['block']['enum']),
      ('upload.kind', col_in('upload', 'kind'), C['upload_kind']['enum']),
      ('upload.status (без needs_mapping: только API)', col_in('upload', 'status'),
       [x for x in S['upload_report']['properties']['status']['enum'] if x != 'needs_mapping']),
      ('anomaly.direction', col_in('anomaly', 'direction'), S['anomaly']['properties']['direction']['enum']),
      ('anomaly.severity', col_in('anomaly', 'severity'), S['anomaly']['properties']['severity']['enum']),
      ('diagnosis.problem_type', col_in('diagnosis', 'problem_type'), C['problem_type']['enum']),
      ('diagnosis.baseline_kind', col_in('diagnosis', 'baseline_kind'), C['baseline_kind']['enum']),
      ('diagnosis.trigger', col_in('diagnosis', 'trigger'), S['diagnosis']['properties']['trigger']['enum']),
      ('wheel.kind', col_in('wheel_snapshot', 'kind'), S['wheel_snapshot']['properties']['kind']['enum']),
      ('wheel_axis.source', col_in('wheel_axis', 'source'), S['wheel_snapshot']['$defs']['axis']['properties']['source']['enum']),
      ('triz.confidence', col_in('triz_hypothesis', 'confidence'), S['triz_hypothesis']['properties']['confidence']['enum']),
      ('profile.card_source', col_in('profile_version', 'card_source'), S['business_profile']['properties']['card_source']['enum']),
      ('llm.task', col_in('llm_call_log', 'task'), S['llm_text_request']['properties']['task']['enum']),
      ('money.direction', col_in('money_row', 'direction'), C['direction_io']['enum']),
      ('registry.module', col_in('indicator_registry', 'module'), S['indicator_registry_item']['properties']['module']['enum']),
      ('registry.unit', col_in('indicator_registry', 'unit'), S['indicator_registry_item']['properties']['unit']['enum']),
    ]
    mb = body('money_row')
    cin = lst(re.search(r"direction = 'in'\s+AND cost_class IN \(([^)]*)\)", mb).group(1))
    cout = lst(re.search(r"direction = 'out' AND cost_class IN \(([^)]*)\)", mb).group(1))
    pairs += [('cost_class in', cin, C['cost_class_in']['enum']), ('cost_class out', cout, C['cost_class_out']['enum'])]
    enums_cur = json.load(open(ROOT + '/registries/enums.json', encoding='utf-8'))['currencies']
    pairs.append(('валюты enums.json', enums_cur, C['currency']['enum']))
    bad = [f'{n}: SQL={a} JSON={b}' for n, a, b in pairs if a != b]
    # реестр показателей
    ins = sql[sql.index('INSERT INTO indicator_registry'):]
    keys = re.findall(r"\('([a-z0-9_]+)',\s+'(?:finance|sales|customers|operations)'", ins)
    if keys != C['indicator_key']['enum']: bad.append('реестр показателей: SQL и JSON различаются')
    reg = json.load(open(ROOT + '/registries/indicator_registry.json', encoding='utf-8'))['items']
    if [r['key'] for r in reg] != keys: bad.append('registries/indicator_registry.json расходится с SQL')
    rows = re.findall(r"\('([a-z0-9_]+)', '(\w+)', '((?:[^']|'')*)', '(\w+)', (NULL|'up'|'down'),\s+'((?:[^']|'')*)'\)", ins)
    sql_reg = [{'key': k, 'module': m, 'name_ru': n.replace("''", "'"), 'unit': u,
                'better': None if b == 'NULL' else b.strip("'"), 'formula_ru': f.replace("''", "'")}
               for k, m, n, u, b, f in rows]
    if sql_reg != reg: bad.append('реестр: module/name_ru/unit/better/formula_ru в SQL и JSON различаются')
    m = re.search(r"better\s+text CHECK \(better IN \(([^)]*)\)\)", body('indicator_registry'))
    if not m or lst(m.group(1)) != [x for x in S['common']['$defs']['better_direction']['anyOf'][0]['enum']]:
        bad.append('indicator_registry.better: SQL и JSON различаются')
    for r in reg:
        e = errors('indicator_registry_item', r)
        if e: bad.append(f'строка реестра {r["key"]}: {e}')
    for col, t in (('order_id', 'sale_row'), ('period_complete', 'indicator'), ('expected', 'anomaly'),
                   ('assessment', 'diagnosis'), ('summary_ru', 'upload'), ('exact_duplicate_rows', 'upload'),
                   ('unmapped_categories', 'upload'), ('formula_ru', 'indicator_registry'),
                   ('better', 'indicator_registry'), ('decomposition_target', 'diagnosis'),
                   ('none_reason_ru', 'wheel_axis'), ('body', 'forecast')):
        if not re.search(rf'^\s+{col}\s', body(t), re.M): bad.append(f'нет колонки {t}.{col} (v1.1)')
    # регулярные выражения и длины
    if "'^[0-9]{4}-(0[1-9]|1[0-2])$'" not in sql or C['period_ym']['pattern'] != '^[0-9]{4}-(0[1-9]|1[0-2])$': bad.append('шаблон периода')
    if "'^p_[a-z0-9_]+$'" not in sql or S['triz_hypothesis']['properties']['pair_code']['pattern'] != '^p_[a-z0-9_]+$': bad.append('шаблон pair_code')
    if 'varchar(800)' not in sql or S['business_profile']['properties']['card_text']['maxLength'] != 800: bad.append('длина card_text')
    if not all(re.fullmatch(r'^[a-z][a-z0-9_]{1,40}$', k) for k in keys): bad.append('ключ показателя не проходит шаблон SQL')
    # анкета: девять ключей в представлении v_current_profile совпадают с контрактом
    vkeys = re.findall(r"'(q\d\d_[a-z_]+)'", sql[sql.index('CREATE VIEW v_current_profile'):])
    if vkeys != list(S['business_profile']['properties']['answers']['properties']): bad.append('ключи анкеты: view и контракт')
    for col in ('llm_used_fallback', 'llm_numbers_verified'):
        if not re.search(rf'^\s+{col}\s+boolean NOT NULL', body('triz_hypothesis'), re.M):
            bad.append(f'triz_hypothesis.{col}: в JSON обязательное boolean, в SQL должно быть NOT NULL')
    return bad, len(pairs) + 14


# ---------------- v1.1: примеры на диске, правила, реестр гипотез, row_hash ----------------
def schema_for_example(fn):
    base = fn[:-len('.example.json')]
    parts = base.split('.')
    if parts[0] in ('api_requests', 'api_summaries'):
        return f'{parts[0]}#{parts[1]}'
    return parts[0]


def check_examples_on_disk():
    bad, n = [], 0
    for p in sorted(glob.glob(ROOT + '/examples/*.example.json')):
        fn = os.path.basename(p); name = schema_for_example(fn)
        e = errors(name, json.load(open(p, encoding='utf-8'))); n += 1
        if e: bad.append(f'{fn}: {e[:3]}')
    return bad, n


def prev_month(p, k):
    y, m = map(int, p.split('-')); t = y * 12 + m - 1 - k
    return f'{t // 12:04d}-{t % 12 + 1:02d}'


MEASURES = json.load(open(ROOT + '/registries/enums.json', encoding='utf-8'))['hot_spot_measures_by_problem']


def diag_rules(d):
    """Правила, которые схема не выражает: R3, R4, R5, R17, R19 (cash_gap с окном 12 месяцев)."""
    bad = []
    lag = 1 if d['baseline_kind'] == 'prev_period' else 12
    if d['baseline_period'] != prev_month(d['period'], lag): bad.append('R3: baseline_period')
    s = sum(x['contribution_abs'] for x in d['decomposition'])
    t = d['decomposition_target']
    if d['decomposition'] and abs(s - t) > 0.01 * len(d['decomposition']):
        bad.append(f"R4: сумма факторов {s:.2f} ≠ decomposition_target {t}")
    if d['problem_type'] != 'cash_gap' and abs(t - d['headline']['change_abs']) > 0.005:
        bad.append(f"R4: decomposition_target {t} ≠ headline.change_abs {d['headline']['change_abs']}")
    for x in d['decomposition']:
        if t and x['contribution_pct'] is not None and abs(x['contribution_pct'] - x['contribution_abs'] / t * 100) > 0.05:
            bad.append(f"R4: contribution_pct {x['factor']}")
    for h in d['hypotheses']:
        if not h['code'].startswith(f"h_{d['problem_type']}_"): bad.append(f"R5: {h['code']}")
    for x in d['hot_spots']:
        if x['measure'] not in MEASURES[d['problem_type']]: bad.append(f"R17: measure {x['measure']}")
    a = d.get('assessment')
    if a:
        hs = {(x['dimension'], x['member']): x for x in d['hot_spots']}
        for x in a['hot_spots_detail']:
            h = hs.get((x['dimension'], x['member']))
            if h is None: bad.append(f"R17: hot_spots_detail {x['member']} нет в hot_spots"); continue
            if abs(h['contribution_abs'] - (x['value'] - x['baseline_value'])) > 0.01:
                bad.append(f"R17: {x['member']}: contribution_abs ≠ value − baseline_value")
        if (d['problem_type'] == 'cash_gap' and d['baseline_kind'] == 'same_period_last_year' and a.get('expected')
                and abs(a['expected']['dev_abs'] - t) > 0.01):
            bad.append(f"R19: cash_gap, окно 12 месяцев: dev_abs {a['expected']['dev_abs']} ≠ decomposition_target {t}")
    return bad


def check_diag_examples():
    bad, n = [], 0
    for p in sorted(glob.glob(ROOT + '/examples/diagnosis*.example.json')):
        b = diag_rules(json.load(open(p, encoding='utf-8'))); n += 1
        bad += [f'{os.path.basename(p)}: {x}' for x in b]
    # правило R4 должно ловить ошибку суммы
    broken = deep(VALID['diagnosis'], ['decomposition', 0, 'contribution_abs'], -1)
    if not any(x.startswith('R4') for x in diag_rules(broken)): bad.append('проверка R4 не ловит неверную сумму')
    if not any(x.startswith('R4') for x in diag_rules(mut(VALID['diagnosis'], decomposition_target=-1))):
        bad.append('проверка R4 не ловит неверный decomposition_target')
    if not any(x.startswith('R17') for x in diag_rules(deep(VALID['diagnosis'], ['assessment', 'hot_spots_detail', 0, 'value'], 1))):
        bad.append('проверка R17 не ловит value − baseline_value ≠ contribution_abs')
    ag = glob.glob(ROOT + '/examples/diagnosis.agency_cash_gap*.example.json')
    if ag:
        x = deep(json.load(open(ag[0], encoding='utf-8')), ['assessment', 'expected', 'dev_abs'], -11325021.56)
        if not any(r.startswith('R19') for r in diag_rules(x)): bad.append('проверка R19 не ловит dev_abs ≠ decomposition_target')
    return bad, n


def impact_rules_path():
    for p in (os.environ.get('CH5_IMPACT_RULES'), os.path.join(ROOT, '..', 'backend', 'profile', 'impact_rules.json')):
        if p and os.path.exists(p): return p
    return None


def check_hypotheses():
    bad = []
    reg = json.load(open(ROOT + '/registries/hypotheses.json', encoding='utf-8'))['hypotheses']
    codes = [h['code'] for h in reg]
    if len(codes) != len(set(codes)): bad.append('повтор кода в реестре гипотез')
    pat = re.compile(SCHEMAS['diagnosis']['properties']['hypotheses']['items']['properties']['code']['pattern'])
    for h in reg:
        if not pat.match(h['code']): bad.append(f"код вне шаблона: {h['code']}")
        if not h['code'].startswith(f"h_{h['problem_type']}_"): bad.append(f"тип не совпадает: {h['code']}")
        for k in ('title_ru', 'text_ru', 'check_ru'):
            if not h.get(k): bad.append(f"{h['code']}: пустое {k}")
    used = []
    for p in sorted(glob.glob(ROOT + '/examples/diagnosis*.example.json')):
        used += [h['code'] for h in json.load(open(p, encoding='utf-8'))['hypotheses']]
    used += [h['code'] for h in VALID['diagnosis']['hypotheses']] + [h['code'] for h in VALID['report']['hypotheses']]
    # text_ru гипотез в примерах Diagnosis = text_ru реестра после подстановки {member} (описание реестра, v1.2.5)
    lib = {h['code']: h for h in reg}
    for p in sorted(glob.glob(ROOT + '/examples/diagnosis*.example.json')):
        for h in json.load(open(p, encoding='utf-8'))['hypotheses']:
            t = lib.get(h['code'], {}).get('text_ru')
            if t is None: continue
            pat = '^' + re.escape(t).replace(re.escape('{member}'), '.+') + '$'
            if not re.match(pat, h['text_ru'], re.S):
                bad.append(f"{os.path.basename(p)}: text_ru гипотезы {h['code']} не совпадает с реестром")
    bad += [f'код из примеров не в реестре: {c}' for c in sorted(set(used) - set(codes))]
    ip = impact_rules_path(); n_rules = 0
    if ip:
        rules = json.load(open(ip, encoding='utf-8')); eff = []
        def walk(o):
            if isinstance(o, dict):
                if o.get('type') == 'boost_hypothesis': eff.append(o)
                for v in o.values(): walk(v)
            elif isinstance(o, list):
                for v in o: walk(v)
        walk(rules); n_rules = len(eff)
        for e in eff:
            for pt in e['problem_types']:
                if not any(h['problem_type'] == pt and e['hypothesis_code'] in h['profile_codes'] for h in reg):
                    bad.append(f"impact_rules: {e['hypothesis_code']} ({pt}) нет в profile_codes реестра")
    return bad, len(codes), len(set(used)), n_rules, ip


def check_row_hash():
    sys.path.insert(0, HERE)
    from row_hash_ref import row_hash
    v = json.load(open(HERE + '/row_hash_vectors.json', encoding='utf-8'))['vectors']
    bad = [f"вектор {i + 1}: {x['note_ru']}" for i, x in enumerate(v) if row_hash(x['row'], x['kind']) != x['row_hash_hex']]
    return bad, len(v)


def check_drivers():
    bad = []
    reg = json.load(open(ROOT + '/registries/drivers.json', encoding='utf-8'))['items']
    codes = [d['code'] for d in reg]
    if len(codes) != len(set(codes)): bad.append('повтор кода в drivers.json')
    pat = re.compile(SCHEMAS['wheel_snapshot']['$defs']['axis']['properties']['drivers']['items']['properties']['code']['pattern'])
    blocks = set(SCHEMAS['common']['$defs']['block']['enum'])
    for d in reg:
        if not pat.match(d['code']): bad.append(f"код вне шаблона: {d['code']}")
        if d['block'] not in blocks or not d['code'].startswith(f"d_{d['block']}_"): bad.append(f"ось не совпадает: {d['code']}")
        if (d['kind'] == 'profile') != (d['metric'] is None): bad.append(f"kind и metric не согласованы: {d['code']}")
        if d['kind'] == 'profile' and d['code'] != f"d_{d['block']}_profile": bad.append(f"код анкеты: {d['code']}")
        if d['kind'] == 'data' and '{value}' not in d['template_ru']: bad.append(f"нет {{value}} в шаблоне: {d['code']}")
    by = {d['code']: d for d in reg}
    snaps = [VALID['wheel_snapshot']] + EXTRA_VALID.get('wheel_snapshot', [])
    for p in sorted(glob.glob(ROOT + '/examples/wheel_snapshot*.example.json')):
        snaps.append(json.load(open(p, encoding='utf-8')))
    used = set()
    for snap in snaps:
        for a in snap['axes']:
            for x in a['drivers']:
                used.add(x['code']); d = by.get(x['code'])
                if d is None: bad.append(f"код драйвера не в реестре: {x['code']}"); continue
                if d['block'] != a['block']: bad.append(f"{x['code']} на оси {a['block']}")
                if 'metric' in x and x['metric'] != d['metric']: bad.append(f"{x['code']}: metric {x['metric']} ≠ {d['metric']}")
    return bad, len(reg), len(used)


def check_sql_statements():
    """Каждый оператор schema.sql и миграций начинается с ключевого слова: ловит обрывки текста между операторами (ошибка v1.2)."""
    bad, n = [], 0
    for p in [SQL_PATH] + sorted(glob.glob(ROOT + '/migrations/*.sql')):
        s = open(p, encoding='utf-8').read()
        s = re.sub(r"'(?:[^']|'')*'", "''", s); s = re.sub(r'--[^\n]*', '', s)
        for c in (x.strip() for x in s.split(';')):
            if not c: continue
            n += 1
            if not re.match(r'(CREATE|INSERT|ALTER|UPDATE|BEGIN|COMMIT|DROP)\b', c):
                bad.append(f'{os.path.basename(p)}: лишний текст «{c[:50]}»')
    return bad, n


def check_triz_pairs():
    """Реестр registries/triz_pairs.json (запрос Ч18, R8 v1.2.6) и согласованность примера TrizHypothesis."""
    triz = json.load(open(ROOT + '/registries/triz_pairs.json', encoding='utf-8'))
    blocks = set(SCHEMAS['common']['$defs']['block']['enum'])
    bad, codes = [], set()
    src = {x['id'] for x in triz.get('sources', [])}
    for it in triz['items']:
        c = it['code']
        if not re.match(r'^p_[a-z0-9_]+$', c) or c in codes: bad.append(c + ': код')
        codes.add(c)
        a = it['axes']
        if len(a) != 2 or a[0] == a[1] or not set(a) <= blocks: bad.append(c + ': оси')
        p = it['principles']
        if not 1 <= len(p) <= 5 or len(set(p)) != len(p) or not all(1 <= n <= 40 for n in p): bad.append(c + ': приёмы')
        cond = it.get('condition')
        if cond is not None:
            drv = [d for d in DRIVERS.values() if d['block'] == cond['axis'] and d['metric'] == cond['metric']]
            if cond['axis'] not in a or not drv: bad.append(c + ': condition не согласовано с осями и drivers.json')
        if not set(re.findall(r'\bS\d+\b', it.get('basis_ru', ''))) <= src: bad.append(c + ': неизвестный источник')
        for k in ('{strong_score}', '{weak_score}'):
            if k not in it['contradiction_ru']: bad.append(f'{c}: нет {k} в contradiction_ru')
    d = triz['defaults']
    if not (d['weak_max'] < d['strong_min'] and d['gap_min'] <= d['medium_gap_min'] and d['max_per_snapshot'] >= 1):
        bad.append('defaults несогласованы')
    by = {i['code']: i for i in triz['items']}
    exs = [VALID['triz_hypothesis']] + EXTRA_VALID.get('triz_hypothesis', [])
    for p in sorted(glob.glob(ROOT + '/examples/triz_hypothesis*.example.json')):
        exs.append(json.load(open(p, encoding='utf-8')))
    for ex in exs:
        pair = by.get(ex['pair_code'])
        if pair is None or pair['axes'] != ex['axes']:
            bad.append(f"пример TrizHypothesis {ex['pair_code']} не согласован с реестром (код или оси)"); continue
        nums = [x['number'] for x in ex['principles']]
        if len(set(nums)) != len(nums) or not set(nums) <= set(pair['principles']):
            bad.append(f"пример TrizHypothesis {ex['pair_code']}: приёмы {nums} не из items[].principles")
    return bad, len(triz['items']), len(exs)


def check_forecast_table():
    """Таблица forecast (v1.2.6): ключ из реестра, тело — объект Forecast с тем же key; пример Forecast проходит схему."""
    bad = []
    m = re.search(r'CREATE TABLE forecast \((.*?)\n\);', open(SQL_PATH, encoding='utf-8').read(), re.S)
    if not m: return ['нет таблицы forecast в schema.sql'], 0
    b = m.group(1)
    for pat, msg in ((r'key\s+text NOT NULL REFERENCES indicator_registry \(key\)', 'key не ссылается на indicator_registry'),
                     (r"body\s+jsonb NOT NULL CHECK \(jsonb_typeof\(body\) = 'object' AND body->>'key' = key\)", 'нет проверки body->>key = key'),
                     (r'PRIMARY KEY \(company_id, key\)', 'ключ таблицы не (company_id, key)')):
        if not re.search(pat, b): bad.append('forecast: ' + msg)
    keys = {i['key'] for i in json.load(open(ROOT + '/registries/indicator_registry.json', encoding='utf-8'))['items']}
    bodies = [VALID['forecast']] + EXTRA_VALID.get('forecast', [])
    for p in sorted(glob.glob(ROOT + '/examples/forecast*.example.json')):
        bodies.append(json.load(open(p, encoding='utf-8')))
    for f in bodies:
        e = errors('forecast', f)
        if e: bad.append(f"forecast.body не проходит forecast.schema.json: {e[:1]}")
        if f['key'] not in keys: bad.append(f"forecast.body.key {f['key']} не в реестре")
    return bad, len(bodies)

def main():
    fails = []; n = 0
    for name, s in SCHEMAS.items():
        Draft202012Validator.check_schema(s); n += 1
    print(f'метасхема: {len(SCHEMAS)} файлов схем корректны')
    ok = 0
    for name, inst in VALID.items():
        e = errors(name, inst); ok += 1
        if e: fails.append(f'валидный пример {name}: {e}')
    for name, lst_ in EXTRA_VALID.items():
        for i, inst in enumerate(lst_):
            e = errors(name, inst); ok += 1
            if e: fails.append(f'доп. валидный пример {name}[{i}]: {e}')
    for name, inst in API_VALID.items():
        e = errors(name, inst); ok += 1
        if e: fails.append(f'валидный пример {name}: {e}')
    print(f'валидные примеры: {ok} проверено')
    rej = 0
    for name, inst, why in INVALID:
        if errors(name, inst): rej += 1
        else: fails.append(f'НЕ отвергнуто ({name}): {why}')
    print(f'невалидные данные: отвергнуто {rej} из {len(INVALID)}')
    bad, k = check_sql()
    print(f'сверка со schema.sql: {k} проверок, расхождений {len(bad)}')
    fails += ['SQL: ' + b for b in bad]
    b, k = check_examples_on_disk(); fails += b
    print(f'файлы examples/: {k} проверено, ошибок {len(b)}')
    b, k = check_diag_examples(); fails += b
    print(f'правила R3-R5, R17 (value − baseline_value), R19 (cash_gap) на примерах Diagnosis: {k} файлов, нарушений {len(b)}')
    b, nh, nu, nr, ip = check_hypotheses(); fails += b
    print(f'реестр гипотез: {nh} кодов; кодов в примерах {nu}; правил boost_hypothesis Ч5 {nr}'
          + ('' if ip else ' (impact_rules.json не найден: задайте CH5_IMPACT_RULES)') + f'; ошибок {len(b)}')
    b, k = check_sql_statements(); fails += b
    print(f'операторы SQL (schema.sql и миграции): {k}, лишнего текста {len(b)}')
    b, n, k = check_triz_pairs(); fails += b
    print(f'реестр ТРИЗ-пар: {n} пар, примеров TrizHypothesis {k}; ошибок {len(b)}')
    b, k = check_forecast_table(); fails += b
    print(f'таблица forecast: тел Forecast проверено {k}; ошибок {len(b)}')
    b, n, k = check_drivers(); fails += b
    print(f'реестр драйверов: {n} кодов, в примерах колеса {k}; ошибок {len(b)}')
    b, k = check_row_hash(); fails += b
    print(f'row_hash (R11): {k} векторов, расхождений {len(b)}')
    if fails:
        print('\nОШИБКИ:'); [print(' -', f) for f in fails]; return 1
    print('\nВСЕ ПРОВЕРКИ ПРОЙДЕНЫ'); return 0

def test_all():
    assert main() == 0

if __name__ == '__main__':
    if '--write-examples' in sys.argv:
        os.makedirs(ROOT + '/examples', exist_ok=True)
        for name, inst in VALID.items():
            json.dump(inst, open(f'{ROOT}/examples/{name}.example.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
        for name, inst in API_VALID.items():
            json.dump(inst, open(f"{ROOT}/examples/{name.replace('#', '.')}.example.json", 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
        print('examples written')
    sys.exit(main())
