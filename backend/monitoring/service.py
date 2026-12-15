"""Точка входа модуля мониторинга.

run_monitoring(sales_rows, money_rows, company) -> MonitoringResult
Вход: очищенные SaleRow и MoneyRow (с cost_class) по контрактам v1.2.4 и Company.
Выход: indicators (Indicator), anomalies (Anomaly), forecasts (Forecast) по контрактам v1.2.4, data_quality.
Внутренние подробности (не контракт): anomaly_details, forecast_details (проверка всех
методов-кандидатов), table (месяц × 29 ключей реестра), low_volume (правило малого объёма).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

import pandas as pd

from .anomalies import AnomalyConfig, detect, low_volume
from .forecast import ForecastConfig, forecast_all, to_forecast_contract
from .indicators import monthly_table, to_indicator_records
from .prepare import Company, DataQuality, complete_periods, prepare_money, prepare_sales


@dataclass
class MonitoringResult:
    indicators: list[dict]
    anomalies: list[dict]
    forecasts: list[dict]
    data_quality: dict
    periods: list[str]
    complete_periods: list[str]
    table: pd.DataFrame = field(repr=False)
    anomaly_details: list[dict] = field(default_factory=list, repr=False)
    forecast_details: list[dict] = field(default_factory=list, repr=False)
    low_volume: dict = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"indicators": self.indicators, "anomalies": self.anomalies, "forecasts": self.forecasts,
                "data_quality": self.data_quality, "periods": self.periods,
                "complete_periods": self.complete_periods}


def run_monitoring(sales_rows, money_rows, company: Company | Mapping[str, Any],
                   category_map: Mapping[tuple[str, str], str] | None = None,
                   anomaly_config: AnomalyConfig | None = None,
                   forecast_config: ForecastConfig | None = None,
                   with_forecast: bool = True) -> MonitoringResult:
    if not isinstance(company, Company):
        company = Company.from_dict(company)
    dq = DataQuality()
    sales = prepare_sales(sales_rows, dq)
    money = prepare_money(money_rows, dq, category_map)
    table = monthly_table(sales, money, company, dq)
    periods = list(table.index)
    full = complete_periods(sales, money, periods)
    if len(full) < len(periods):
        dq.notes.append(f"Период {periods[-1]} неполный: показатели посчитаны, но в поиск отклонений "
                        f"и прогноз он не входит")
    indicators = to_indicator_records(table, full)
    acfg = anomaly_config or AnomalyConfig()
    anomalies, details = detect(table, full, acfg)
    lv = low_volume(table.loc[[p for p in full if p in table.index]], acfg)
    if lv["applies"]:
        dq.notes.append(f"В среднем {lv['mean_sales_count']:.1f} продаж в месяц за последние {lv['months']} мес. "
                        f"(< {acfg.low_volume_sales:.0f}): уровень статистических отклонений не выше low")
    fcfg = forecast_config or ForecastConfig()
    fdetails = forecast_all(table, full, fcfg) if with_forecast else []
    forecasts = []
    for fc in fdetails:
        rec = to_forecast_contract(fc, fcfg)
        if rec is None:
            dq.notes.append(f"Прогноз {fc['indicator_key']} без интервала не выдан (мало точек проверки)")
        else:
            forecasts.append(rec)
    return MonitoringResult(indicators=indicators, anomalies=anomalies, forecasts=forecasts,
                            data_quality=dq.to_dict(), periods=periods, complete_periods=full,
                            table=table, anomaly_details=details, forecast_details=fdetails, low_volume=lv)
