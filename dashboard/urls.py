
from django.contrib import admin
from django.urls import path
from django.shortcuts import render

urlpatterns = [
    path('admin/', admin.site.urls),

    path('', lambda request: render(request, 'index.html'), name='index'),
    path('books/', lambda request: render(request, 'books.html'), name='books'),
    path('users/', lambda request: render(request, 'users.html'), name='users'),
    path('orders/', lambda request: render(request, 'orders.html'), name='orders'),
    path('sales/', lambda request: render(request, 'sales.html'), name='sales'),
]
