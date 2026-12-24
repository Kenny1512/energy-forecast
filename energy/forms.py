from django import forms

from .models import Home, MeterReading
from .services.weather_loader import WeatherLoadError, geocode_city


class BootstrapFormMixin:
    """Добавляет Bootstrap-класс всем полям формы."""

    def _apply_bootstrap(self):
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class HomeForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Home
        fields = ["name", "city", "area", "base_temp"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()

    def clean_city(self):
        """Проверяет город через геокодер и запоминает координаты."""
        city = self.cleaned_data["city"].strip()
        try:
            self._latitude, self._longitude, official_name = geocode_city(city)
        except WeatherLoadError as exc:
            raise forms.ValidationError(str(exc))
        return official_name

    def save(self, commit=True):
        home = super().save(commit=False)
        home.latitude = self._latitude
        home.longitude = self._longitude
        if commit:
            home.save()
        return home


class MeterReadingForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = MeterReading
        fields = ["date", "value"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, home, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.home = home  # нужно, чтобы MeterReading.clean() знала жильё
        self._apply_bootstrap()

    def clean(self):
        cleaned = super().clean()
        day = cleaned.get("date")
        if day and MeterReading.objects.filter(home=self.instance.home, date=day).exists():
            self.add_error("date", "Показание на эту дату уже есть.")
        return cleaned


class ForecastForm(BootstrapFormMixin, forms.Form):
    period_days = forms.IntegerField(label="Горизонт прогноза, дней", min_value=1, max_value=16, initial=14)
    base_temp = forms.FloatField(label="Базовая температура, °C", min_value=5, max_value=25, initial=18)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()