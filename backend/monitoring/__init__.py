"""Мониторинг: показатели по месяцам, отклонения, прогноз (Часть Ч7)."""
from .anomalies import AnomalyConfig, detect, low_volume
from .forecast import ForecastConfig, forecast_all, forecast_series, to_forecast_contract
from .indicators import monthly_table, to_indicator_records
from .prepare import (Company, DataQuality, choose_cogs_source, choose_sales_count_source, prepare_money,
                      prepare_sales, sales_count_by_period)
from .registry import ANOMALY_KEYS, FORECAST_KEYS, KEYS, REGISTRY
from .service import MonitoringResult, run_monitoring

__all__ = [
    "AnomalyConfig", "ForecastConfig", "Company", "DataQuality", "MonitoringResult",
    "run_monitoring", "monthly_table", "to_indicator_records", "detect", "forecast_all",
    "forecast_series", "to_forecast_contract", "prepare_sales", "prepare_money", "REGISTRY", "KEYS",
    "ANOMALY_KEYS", "FORECAST_KEYS", "low_volume", "choose_cogs_source", "choose_sales_count_source",
    "sales_count_by_period",
]
