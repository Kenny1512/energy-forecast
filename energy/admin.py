from django.contrib import admin

from .models import ForecastReport, Home, MeterReading, Tariff, WeatherDay


@admin.register(Home)
class HomeAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "area", "base_temp")
    search_fields = ("name", "city")
    list_filter = ("city",)


@admin.register(Tariff)
class TariffAdmin(admin.ModelAdmin):
    list_display = ("home", "price_per_kwh", "valid_from")
    list_filter = ("home",)
    search_fields = ("home__name",)


@admin.register(MeterReading)
class MeterReadingAdmin(admin.ModelAdmin):
    list_display = ("home", "date", "value")
    list_filter = ("home",)
    search_fields = ("home__name",)
    date_hierarchy = "date"


@admin.register(WeatherDay)
class WeatherDayAdmin(admin.ModelAdmin):
    list_display = ("home", "date", "temp_mean", "temp_min", "temp_max", "is_forecast")
    list_filter = ("home", "is_forecast")
    search_fields = ("home__name",)
    date_hierarchy = "date"


@admin.register(ForecastReport)
class ForecastReportAdmin(admin.ModelAdmin):
    list_display = ("home", "created_at", "period_days", "predicted_kwh", "predicted_cost", "r_squared")
    list_filter = ("home",)
    search_fields = ("home__name",)