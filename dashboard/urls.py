from django.urls import path

from . import views

app_name = 'dashboard'

urlpatterns = [
    path('', views.dashboard_home, name='index'),
    path('books/', views.book_list, name='books'),
    path('books/<int:pk>/delete/', views.delete_book, name='delete_book'),
    path('users/', views.user_list, name='users'),
    path('orders/', views.order_list, name='orders'),
    path('orders/<int:pk>/', views.order_detail, name='order_detail'),
    path('orders/<int:pk>/status/', views.update_order_status, name='update_order_status'),
    path('sales/', views.sales, name='sales'),
]
