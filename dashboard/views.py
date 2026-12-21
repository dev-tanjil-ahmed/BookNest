from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import user_passes_test
from django.db.models import Avg, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from catalog.models import Book
from orders.models import Order

User = get_user_model()

# Orders that count as real revenue (cancelled / still-processing orders do not).
REVENUE_STATUSES = (
    Order.Status.CONFIRMED,
    Order.Status.SHIPPED,
    Order.Status.DELIVERED,
)

# Cancelling needs stock to be restored, so it stays in the customer cancel flow.
DASHBOARD_STATUSES = (
    Order.Status.PROCESSING,
    Order.Status.CONFIRMED,
    Order.Status.SHIPPED,
    Order.Status.DELIVERED,
)


def is_admin(user):
    return user.is_authenticated and user.is_staff


staff_required = user_passes_test(is_admin, login_url='login')


@staff_required
def dashboard_home(request):
    revenue_orders = Order.objects.filter(status__in=REVENUE_STATUSES)
    context = {
        'total_books': Book.objects.count(),
        'total_users': User.objects.count(),
        'total_orders': Order.objects.count(),
        'total_sales': revenue_orders.aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00'),
    }
    return render(request, 'dashboard/index.html', context)


@staff_required
def book_list(request):
    books = Book.objects.select_related('author', 'category')
    return render(request, 'dashboard/books.html', {'books': books})


@staff_required
@require_POST
def delete_book(request, pk):
    book = get_object_or_404(Book, pk=pk)
    title = book.title
    book.delete()
    messages.success(request, f"'{title}' was deleted.")
    return redirect('dashboard:books')


@staff_required
def user_list(request):
    users = User.objects.order_by('-date_joined')
    return render(request, 'dashboard/users.html', {'users': users})


@staff_required
def order_list(request):
    orders = Order.objects.select_related('user').order_by('-id')
    return render(request, 'dashboard/orders.html', {'orders': orders})


@staff_required
def order_detail(request, pk):
    order = get_object_or_404(
        Order.objects.select_related('user').prefetch_related('items'), pk=pk
    )
    return render(request, 'dashboard/order_details.html', {
        'order': order,
        'status_choices': [
            (value, label) for value, label in Order.Status.choices
            if value in DASHBOARD_STATUSES
        ],
    })


@staff_required
@require_POST
def update_order_status(request, pk):
    order = get_object_or_404(Order, pk=pk)
    new_status = request.POST.get('status')

    if order.status == Order.Status.CANCELLED:
        messages.error(request, 'A cancelled order cannot be changed.')
    elif new_status not in DASHBOARD_STATUSES:
        messages.error(request, 'Invalid status.')
    else:
        order.status = new_status
        order.save(update_fields=['status', 'updated_at'])
        messages.success(request, f'Order #{order.pk} is now {order.get_status_display()}.')
    return redirect('dashboard:order_detail', pk=order.pk)


@staff_required
def sales(request):
    orders = Order.objects.select_related('user').filter(
        status__in=REVENUE_STATUSES
    ).order_by('-id')
    stats = orders.aggregate(total=Sum('total_amount'), average=Avg('total_amount'))
    return render(request, 'dashboard/sales.html', {
        'orders': orders,
        'total_sales': stats['total'] or Decimal('0.00'),
        'total_orders': orders.count(),
        'average_order': (stats['average'] or Decimal('0.00')).quantize(Decimal('0.01')),
    })
