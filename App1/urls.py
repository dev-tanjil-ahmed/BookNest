
from django.urls import path
from .views import log_in, sign_up, verify_otp

urlpatterns = [
    path('', log_in, name = 'sign_in'),
    path('sign-up/', sign_up, name = 'sign_up'),
    path('verify-otp/', verify_otp, name = 'verify_otp')
]