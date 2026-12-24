from django.core.management.base import BaseCommand, CommandError

from energy.models import Home
from energy.services.weather_loader import WeatherLoadError, refresh_weather


class Command(BaseCommand):
    help = "Загружает погоду из Open-Meteo для одного или всех жилищ."

    def add_arguments(self, parser):
        parser.add_argument("--home", type=int, help="ID жилья (по умолчанию все)")
        parser.add_argument("--forecast-days", type=int, default=14, help="Горизонт прогноза, 1-16")

    def handle(self, *args, **options):
        homes = Home.objects.all()
        if options["home"]:
            homes = homes.filter(pk=options["home"])
        if not homes:
            raise CommandError("Жильё не найдено.")

        for home in homes:
            try:
                count = refresh_weather(home, options["forecast_days"])
            except WeatherLoadError as exc:
                self.stderr.write(self.style.ERROR(f"{home}: {exc}"))
                continue
            self.stdout.write(self.style.SUCCESS(f"{home}: обработано дней: {count}."))