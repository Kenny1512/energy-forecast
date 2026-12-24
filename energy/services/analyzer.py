"""Анализ зависимости потребления электроэнергии от температуры."""
from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
import pandas as pd
from django.db.models import Avg
from django.utils import timezone

from energy.models import ForecastReport, WeatherDay

MIN_INTERVALS = 4  # минимум периодов между показаниями для регрессии
ANOMALY_SIGMA = 2.0  # порог аномалии в стандартных отклонениях
MAX_PERIOD_DAYS = 16


class AnalysisError(Exception):
    """Недостаточно данных для расчёта."""


@dataclass
class AnalysisResult:
    report: ForecastReport
    intervals: list
    anomalies: list
    avg_forecast_temp: float


class ConsumptionAnalyzer:
    """Строит зависимость потребления от температуры и прогнозирует счёт."""

    def __init__(self, home, base_temp=None):
        self.home = home
        self.base_temp = home.base_temp if base_temp is None else base_temp
        self.intervals = None
        self.slope = None
        self.intercept = None
        self.r_squared = None

    def _load_weather(self):
        """Погода жилья с градусо-днями в виде таблицы Pandas."""
        rows = list(WeatherDay.objects.filter(home=self.home).values_list("date", "temp_mean"))
        if not rows:
            raise AnalysisError("Нет данных о погоде. Сначала загрузите погоду.")
        weather = pd.DataFrame(rows, columns=["date", "temp_mean"])
        weather["date"] = pd.to_datetime(weather["date"])
        weather["hdd"] = (self.base_temp - weather["temp_mean"]).clip(lower=0)
        return weather.set_index("date").sort_index()

    def build_intervals(self):
        """Периоды между показаниями: расход в день и средние градусо-дни."""
        rows = list(self.home.readings.values_list("date", "value"))
        if len(rows) < 2:
            raise AnalysisError("Нужно минимум два показания счётчика.")
        readings = pd.DataFrame(rows, columns=["date", "value"])
        readings["date"] = pd.to_datetime(readings["date"])
        readings["value"] = readings["value"].astype(float)
        readings = readings.sort_values("date").reset_index(drop=True)
        weather = self._load_weather()

        result = []
        for i in range(1, len(readings)):
            start, end = readings.loc[i - 1, "date"], readings.loc[i, "date"]
            days = (end - start).days
            kwh = readings.loc[i, "value"] - readings.loc[i - 1, "value"]
            period_hdd = weather.loc[start:end - pd.Timedelta(days=1), "hdd"]
            if len(period_hdd) < days:
                continue  # для периода нет полной погоды
            result.append(
                {
                    "start": start.date(),
                    "end": end.date(),
                    "days": days,
                    "kwh": kwh,
                    "kwh_per_day": kwh / days,
                    "hdd_per_day": period_hdd.mean(),
                }
            )
        if len(result) < MIN_INTERVALS:
            raise AnalysisError(
                f"Слишком мало данных: нужно минимум {MIN_INTERVALS} периода между показаниями с погодой."
            )
        self.intervals = pd.DataFrame(result)
        return self.intervals

    def fit(self):
        """Линейная регрессия: кВт·ч в день от градусо-дней."""
        data = self.build_intervals()
        x = data["hdd_per_day"].to_numpy()
        y = data["kwh_per_day"].to_numpy()
        if np.ptp(x) == 0:
            raise AnalysisError("Температура во всех периодах одинакова: зависимость построить нельзя.")

        slope, intercept = np.polyfit(x, y, 1)
        self.slope, self.intercept = float(slope), float(intercept)

        predicted = self.intercept + self.slope * x
        ss_res = float(((y - predicted) ** 2).sum())
        ss_tot = float(((y - y.mean()) ** 2).sum())
        self.r_squared = 1 - ss_res / ss_tot if ss_tot else None

        data["predicted_per_day"] = predicted
        data["residual"] = y - predicted
        return self

    def find_anomalies(self):
        """Периоды, где расход сильно отличается от расчётного."""
        data = self.intervals
        std = data["residual"].std()
        if not std or pd.isna(std):
            return []
        flagged = data[data["residual"].abs() > ANOMALY_SIGMA * std]
        return [
            {**row, "kind": "перерасход" if row["residual"] > 0 else "экономия"}
            for row in flagged.to_dict("records")
        ]

    def predict(self, period_days):
        """Прогноз потребления (кВт·ч) на period_days дней, начиная с сегодня."""
        today = timezone.localdate()
        weather = WeatherDay.objects.filter(
            home=self.home, date__gte=today, date__lt=today + timedelta(days=period_days)
        )
        if weather.count() < period_days:
            raise AnalysisError("Нет прогноза погоды на весь период. Загрузите погоду.")

        temps = pd.Series(list(weather.values_list("temp_mean", flat=True)))
        hdd = (self.base_temp - temps).clip(lower=0)
        per_day = (self.intercept + self.slope * hdd).clip(lower=0)
        avg_temp = weather.aggregate(avg=Avg("temp_mean"))["avg"]
        return float(per_day.sum()), avg_temp

    def _current_price(self):
        tariff = (
            self.home.tariffs.filter(valid_from__lte=timezone.localdate())
            .order_by("-valid_from")
            .first()
        )
        if tariff is None:
            raise AnalysisError("Для жилья не задан тариф.")
        return tariff.price_per_kwh

    def analyze(self, period_days):
        """Полный расчёт: зависимость, прогноз, стоимость, аномалии, сохранение отчёта."""
        if not 1 <= period_days <= MAX_PERIOD_DAYS:
            raise AnalysisError(f"Горизонт прогноза: от 1 до {MAX_PERIOD_DAYS} дней.")
        self.fit()
        kwh, avg_temp = self.predict(period_days)
        total_kwh = Decimal(str(round(kwh, 2)))
        cost = (total_kwh * self._current_price()).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        report = ForecastReport.objects.create(
            home=self.home,
            period_days=period_days,
            base_temp=self.base_temp,
            predicted_kwh=total_kwh,
            predicted_cost=cost,
            slope=self.slope,
            intercept=self.intercept,
            r_squared=self.r_squared,
        )
        return AnalysisResult(
            report=report,
            intervals=self.intervals.to_dict("records"),
            anomalies=self.find_anomalies(),
            avg_forecast_temp=avg_temp,
        )