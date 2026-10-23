from django.urls import path

from coda.apps.reporting.views.home import reporting_home
from coda.apps.reporting.views.plotly_js import plotly_js

app_name = "reporting"

urlpatterns = [
    path("", reporting_home, name="home"),
    path("plotly.js", plotly_js, name="plotly_js"),
]
