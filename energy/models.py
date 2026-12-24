from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Home(models.Model):
    """Жильё пользователя."""

    name = models.CharField("Название", max_length=100)
    city = models.CharField("Город", max_length=100)
    latitude = models.FloatField(
        "Широта", validators=[MinValueValidator(-90), MaxValueValidator(90)]
    )
    longitude = models.FloatField(
        "Долгота", validators=[MinValueValidator(-180), MaxValueValidator(180)]
    )
    area = models.DecimalField(
        "Площадь, м²", max_digits=6, decimal_places=1, validators=[MinValueValidator(1)]
    )
    base_temp = models.FloatField(
        "Базовая температура отопления, °C",
        default=18.0,
        validators=[MinValueValidator(5), MaxValueValidator(25)],
    )

    class Meta:
        verbose_name = "Жильё"
        verbose_name_plural = "Жильё"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.city})"


class Tariff(models.Model):
    """Цена электроэнергии, действующая с указанной даты."""

    home = models.ForeignKey(
        Home, on_delete=models.CASCADE, related_name="tariffs", verbose_name="Жильё"
    )
    price_per_kwh = models.DecimalField(
        "Цена, ₽ за кВт·ч",
        max_digits=8,
        decimal_places=4,
        validators=[MinValueValidator(0.0001)],
    )
    valid_from = models.DateField("Действует с")

    class Meta:
        verbose_name = "Тариф"
        verbose_name_plural = "Тарифы"
        ordering = ["home", "-valid_from"]
        constraints = [
            models.UniqueConstraint(
                fields=["home", "valid_from"], name="unique_tariff_per_home_date"
            )
        ]

    def __str__(self):
        return f"{self.home.name}: {self.price_per_kwh} ₽ с {self.valid_from}"


class MeterReading(models.Model):
    """Накопительное показание счётчика."""

    home = models.ForeignKey(
        Home, on_delete=models.CASCADE, related_name="readings", verbose_name="Жильё"
    )
    date = models.DateField("Дата")
    value = models.DecimalField(
        "Показание, кВт·ч",
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        verbose_name = "Показание счётчика"
        verbose_name_plural = "Показания счётчика"
        ordering = ["home", "date"]
        constraints = [
            models.UniqueConstraint(
                fields=["home", "date"], name="unique_reading_per_home_date"
            )
        ]

    def __str__(self):
        return f"{self.home.name}, {self.date}: {self.value}"

    def clean(self):
        super().clean()
        if self.date and self.date > timezone.localdate():
            raise ValidationError({"date": "Дата не может быть в будущем."})

        if self.home_id and self.date and self.value is not None:
            others = MeterReading.objects.filter(home_id=self.home_id).exclude(pk=self.pk)
            previous = others.filter(date__lt=self.date).order_by("-date").first()
            following = others.filter(date__gt=self.date).order_by("date").first()
            if previous and self.value < previous.value:
                raise ValidationError(
                    {"value": f"Показание не может быть меньше предыдущего ({previous.value} от {previous.date})."}
                )
            if following and self.value > following.value:
                raise ValidationError(
                    {"value": f"Показание не может быть больше следующего ({following.value} от {following.date})."}
                )


class WeatherDay(models.Model):
    """Температура за один день для конкретного жилья (факт или прогноз)."""

    home = models.ForeignKey(
        Home, on_delete=models.CASCADE, related_name="weather_days", verbose_name="Жильё"
    )
    date = models.DateField("Дата")
    temp_mean = models.FloatField("Средняя температура, °C")
    temp_min = models.FloatField("Минимальная температура, °C")
    temp_max = models.FloatField("Максимальная температура, °C")
    is_forecast = models.BooleanField("Прогноз", default=False)

    class Meta:
        verbose_name = "Погода за день"
        verbose_name_plural = "Погода по дням"
        ordering = ["home", "date"]
        constraints = [
            models.UniqueConstraint(
                fields=["home", "date"], name="unique_weather_per_home_date"
            ),
            models.CheckConstraint(
                condition=Q(temp_min__lte=F("temp_max")),
                name="weather_min_not_greater_than_max",
            ),
        ]

    def __str__(self):
        return f"{self.home.name}, {self.date}: {self.temp_mean:.1f} °C"


class ForecastReport(models.Model):
    """Результат расчёта прогноза."""

    home = models.ForeignKey(
        Home, on_delete=models.CASCADE, related_name="reports", verbose_name="Жильё"
    )
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    period_days = models.PositiveSmallIntegerField(
        "Горизонт прогноза, дней",
        validators=[MinValueValidator(1), MaxValueValidator(16)],
    )
    base_temp = models.FloatField("Базовая температура, °C")
    predicted_kwh = models.DecimalField("Прогноз, кВт·ч", max_digits=10, decimal_places=2)
    predicted_cost = models.DecimalField("Прогноз стоимости, ₽", max_digits=12, decimal_places=2)
    slope = models.FloatField("Коэффициент, кВт·ч на градусо-день")
    intercept = models.FloatField("Базовая нагрузка, кВт·ч в день")
    r_squared = models.FloatField("R²", null=True, blank=True)

    class Meta:
        verbose_name = "Отчёт о прогнозе"
        verbose_name_plural = "Отчёты о прогнозе"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.home.name}: {self.predicted_kwh} кВт·ч за {self.period_days} дн."