
from django.urls import path
from .views import home
from .views import contact_us

urlpatterns = [
    path('', home, name = 'home'),
    path('contact/', contact_us, name = 'contact')
]