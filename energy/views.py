from django.contrib import messages
from django.db.models import Avg, Count, Max, Min
from django.shortcuts import get_object_or_404, redirect, render

from .forms import ForecastForm, HomeForm, MeterReadingForm
from .models import Home
from .services.analyzer import AnalysisError, ConsumptionAnalyzer
from .services.weather_loader import WeatherLoadError, refresh_weather


def home_list(request):
    homes = Home.objects.annotate(
        readings_count=Count("readings", distinct=True),
        reports_count=Count("reports", distinct=True),
    ).order_by("name")
    return render(request, "energy/home_list.html", {"homes": homes})


def home_create(request):
    if request.method == "POST":
        form = HomeForm(request.POST)
        if form.is_valid():
            home = form.save()
            messages.success(request, "Жильё добавлено.")
            return redirect("energy:home_detail", pk=home.pk)
    else:
        form = HomeForm()
    return render(request, "energy/form_page.html", {"form": form, "title": "Новое жильё"})


def _detail_context(home, forecast_form=None):
    weather = home.weather_days.filter(is_forecast=False).aggregate(
        days=Count("id"),
        avg=Avg("temp_mean"),
        coldest=Min("temp_min"),
        warmest=Max("temp_max"),
    )
    return {
        "home": home,
        "readings": home.readings.order_by("-date")[:12],
        "weather": weather,
        "reports": home.reports.all()[:5],
        "tariff": home.tariffs.order_by("-valid_from").first(),
        "forecast_form": forecast_form
        or ForecastForm(initial={"period_days": 14, "base_temp": home.base_temp}),
    }


def home_detail(request, pk):
    home = get_object_or_404(Home, pk=pk)
    return render(request, "energy/home_detail.html", _detail_context(home))


def reading_create(request, pk):
    home = get_object_or_404(Home, pk=pk)
    if request.method == "POST":
        form = MeterReadingForm(request.POST, home=home)
        if form.is_valid():
            form.save()
            messages.success(request, "Показание сохранено.")
            return redirect("energy:home_detail", pk=home.pk)
    else:
        form = MeterReadingForm(home=home)
    return render(
        request,
        "energy/form_page.html",
        {"form": form, "title": f"Новое показание: {home.name}", "back": home},
    )


def forecast_run(request, pk):
    home = get_object_or_404(Home, pk=pk)
    if request.method != "POST":
        return redirect("energy:home_detail", pk=home.pk)

    form = ForecastForm(request.POST)
    if form.is_valid():
        days = form.cleaned_data["period_days"]
        try:
            refresh_weather(home, days)
            result = ConsumptionAnalyzer(home, form.cleaned_data["base_temp"]).analyze(days)
        except (WeatherLoadError, AnalysisError) as exc:
            messages.error(request, str(exc))
        else:
            return render(request, "energy/forecast_result.html", {"home": home, "result": result})
    return render(request, "energy/home_detail.html", _detail_context(home, forecast_form=form))