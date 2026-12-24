from django.urls import path

from . import views

app_name = "energy"

urlpatterns = [
    path("", views.home_list, name="home_list"),
    path("homes/add/", views.home_create, name="home_create"),
    path("homes/<int:pk>/", views.home_detail, name="home_detail"),
    path("homes/<int:pk>/readings/add/", views.reading_create, name="reading_create"),
    path("homes/<int:pk>/forecast/", views.forecast_run, name="forecast_run"),
]