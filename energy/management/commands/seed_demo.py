from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from energy.models import Home, MeterReading, Tariff

# Потребление за каждый месяц, начиная с декабря 2025 (кВт·ч).
MONTHLY_KWH = [700, 780, 690, 520, 330, 210, 170, 160, 190, 310, 520, 680]
START_VALUE = Decimal("12000")


class Command(BaseCommand):
    help = "Создаёт демо-жильё, тариф и 13 показаний счётчика (можно запускать повторно)."

    @transaction.atomic
    def handle(self, *args, **options):
        home, _ = Home.objects.get_or_create(
        name="Квартира в Екатеринбурге",
        defaults={
            "city": "Екатеринбург",
            "latitude": 56.8389,
            "longitude": 60.6057,
            "area": Decimal("54.0"),
            "base_temp": 18.0,
        },
        )
        Tariff.objects.get_or_create(
            home=home,
            valid_from=date(2025, 12, 1),
            defaults={"price_per_kwh": Decimal("2.7300")},
        )

        value = START_VALUE
        for i, kwh in enumerate([0] + MONTHLY_KWH):
            value += kwh
            year = 2025 + (11 + i) // 12
            month = (11 + i) % 12 + 1
            MeterReading.objects.update_or_create(
                home=home,
                date=date(year, month, 1),
                defaults={"value": value},
            )

        self.stdout.write(
            self.style.SUCCESS(f"Готово: {home.readings.count()} показаний для «{home.name}».")
        )