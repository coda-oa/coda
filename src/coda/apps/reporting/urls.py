from django.urls import path

from coda.apps.reporting.views.export import csv_export
from coda.apps.reporting.views.home import reporting_home
from coda.apps.reporting.views.page import reporting_page, reporting_region
from coda.apps.reporting.views.plotly_js import plotly_js

app_name = "reporting"

urlpatterns = [
    path("", reporting_home, name="home"),
    path("plotly.js", plotly_js, name="plotly_js"),
    path("stats/fundingrequests/", reporting_page, name="stats_fundingrequests"),
    path(
        "stats/fundingrequests/region/",
        reporting_region,
        name="stats_fundingrequests_region",
    ),
    path(
        "stats/fundingrequests/export/<str:dimension_id>/",
        csv_export,
        name="stats_fundingrequests_export",
    ),
]
