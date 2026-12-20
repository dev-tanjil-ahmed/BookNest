from django.urls import path
from . import views

app_name = "payments"

urlpatterns = [
    path(
        "choose/<int:order_id>/",
        views.payment_choose,
        name="payment_choose"
    ),

    path(
        "callback/",
        views.payment_callback,
        name="payment_callback"
    ),

    path(
        "cancel/",
        views.payment_cancel,
        name="payment_cancel"
    ),

    path(
        "result/<int:payment_id>/",
        views.payment_result,
        name="payment_result"
    ),
]