from django.urls import path

from . import views

urlpatterns = [
    path("", views.storefront),
    path("search/", views.compare),
]
