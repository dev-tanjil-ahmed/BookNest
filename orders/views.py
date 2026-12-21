from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from cart.models import Cart
from catalog.models import Book
from .forms import CheckoutForm
from .models import Address, Order, OrderItem


def _delivery_fee(subtotal, city):
    if subtotal >= Decimal('1500.00'):
        return Decimal('0.00')
    if 'dhaka' in city.strip().lower():
        return Decimal('60.00')
    return Decimal('120.00')


@login_required
def checkout(request):
    cart = Cart.objects.filter(user=request.user, is_active=True).first()
    if not cart:
        messages.info(request, 'Your cart is empty.')
        return redirect('cart:cart_detail')

    cart_items = list(cart.items.select_related('book').all())
    if not cart_items:
        messages.info(request, 'Your cart is empty.')
        return redirect('cart:cart_detail')

    if request.method == 'POST':
        form = CheckoutForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                # Lock and re-check every book so a stale cart cannot oversell stock.
                locked_items = []
                for cart_item in cart_items:
                    book = Book.objects.select_for_update().get(pk=cart_item.book_id)
                    if cart_item.quantity > book.stock:
                        messages.error(request, f'Only {book.stock} copy/copies of "{book.title}" are currently available.')
                        return redirect('cart:cart_detail')
                    locked_items.append((cart_item, book))

                subtotal = sum((book.final_price * item.quantity for item, book in locked_items), Decimal('0.00'))
                delivery_fee = _delivery_fee(subtotal, form.cleaned_data['city'])
                order = form.save(commit=False)
                order.user = request.user
                order.subtotal = subtotal
                order.delivery_fee = delivery_fee
                order.total_amount = subtotal + delivery_fee
                order.save()

                for cart_item, book in locked_items:
                    line_total = book.final_price * cart_item.quantity
                    OrderItem.objects.create(
                        order=order,
                        book=book,
                        book_title=book.title,
                        book_author=str(book.author),
                        unit_price=book.final_price,
                        quantity=cart_item.quantity,
                        line_total=line_total,
                    )
                    book.stock -= cart_item.quantity
                    book.save(update_fields=['stock'])

                if form.cleaned_data.get('save_address'):
                    Address.objects.filter(user=request.user, is_default=True).update(is_default=False)
                    Address.objects.create(
                        user=request.user,
                        full_name=order.full_name,
                        phone=order.phone,
                        address=order.address,
                        city=order.city,
                        postal_code=order.postal_code,
                        is_default=True,
                    )

                cart.items.all().delete()
                messages.success(request, f'Order #{order.id} created successfully. Choose your payment method.')
                return redirect('payments:payment_choose', order_id=order.id)
    else:
        initial = {'full_name': request.user.get_full_name() or request.user.username, 'email': request.user.email}
        saved_address = Address.objects.filter(user=request.user, is_default=True).first()
        if saved_address:
            initial.update({
                'full_name': saved_address.full_name,
                'phone': saved_address.phone,
                'address': saved_address.address,
                'city': saved_address.city,
                'postal_code': saved_address.postal_code,
            })
        form = CheckoutForm(initial=initial)

    subtotal = sum((item.book.final_price * item.quantity for item in cart_items), Decimal('0.00'))
    cart_lines = [{'item': item, 'line_total': item.book.final_price * item.quantity} for item in cart_items]
    return render(request, 'orders/checkout.html', {
        'form': form,
        'cart_lines': cart_lines,
        'subtotal': subtotal,
        'delivery_fee': Decimal('0.00'),
    })


@login_required
def my_orders(request):
    orders = Order.objects.filter(user=request.user).prefetch_related('items').select_related('payment')
    return render(request, 'orders/my_orders.html', {'orders': orders})


@login_required
def order_detail(request, order_id):
    order = get_object_or_404(
        Order.objects.prefetch_related('items').select_related('payment'),
        id=order_id,
        user=request.user,
    )
    return render(request, 'orders/order_detail.html', {'order': order})


@login_required
@require_POST
def cancel_order(request, order_id):
    with transaction.atomic():
        order = get_object_or_404(Order.objects.select_for_update(), id=order_id, user=request.user)
        if not order.can_cancel:
            messages.error(request, 'This order can no longer be cancelled.')
            return redirect('orders:order_detail', order_id=order.id)
        if order.stock_restored:
            messages.error(request, 'Stock for this order has already been restored.')
            return redirect('orders:order_detail', order_id=order.id)

        for item in order.items.select_related('book').all():
            if item.book_id:
                book = Book.objects.select_for_update().get(pk=item.book_id)
                book.stock += item.quantity
                book.save(update_fields=['stock'])
        order.cancel()
        order.stock_restored = True
        order.save(update_fields=['stock_restored'])

        payment = getattr(order, 'payment', None)
        if payment and payment.status == 'pending':
            payment.status = 'cancelled'
            payment.save(update_fields=['status'])

    messages.success(request, f'Order #{order.id} has been cancelled.')
    return redirect('orders:order_detail', order_id=order.id)
