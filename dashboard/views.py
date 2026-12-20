from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import user_passes_test
from django.contrib.auth import get_user_model
from django.db.models import Sum

from apps.books.models import Book
from apps.orders.models import Order

User = get_user_model()


def is_admin(user):
    return user.is_authenticated and user.is_staff


@user_passes_test(is_admin)
def dashboard_home(request):
    total_books = Book.objects.count()
    total_users = User.objects.count()
    total_orders = Order.objects.count()

    total_revenue = Order.objects.filter(
        status='completed'
    ).aggregate(total=Sum('total_amount'))['total'] or 0

    context = {
        'total_books': total_books,
        'total_users': total_users,
        'total_orders': total_orders,
        'total_revenue': total_revenue,
    }

    return render(request, 'dashboard/index.html', context)


@user_passes_test(is_admin)
def book_list(request):
    books = Book.objects.all()
    return render(request, 'dashboard/books.html', {'books': books})


@user_passes_test(is_admin)
def delete_book(request, pk):
    if request.method == 'POST':
        book = get_object_or_404(Book, pk=pk)
        book.delete()

    return redirect('dashboard:books')


@user_passes_test(is_admin)
def user_list(request):
    users = User.objects.all()
    return render(request, 'dashboard/users.html', {'users': users})


@user_passes_test(is_admin)
def order_list(request):
    orders = Order.objects.all().order_by('-id')
    return render(request, 'dashboard/orders.html', {'orders': orders})