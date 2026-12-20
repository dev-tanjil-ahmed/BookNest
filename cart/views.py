from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from catalog.models import Book
from .models import Cart, CartItem


def _get_or_create_user_cart(user):
    cart, _ = Cart.objects.get_or_create(user=user, is_active=True)
    return cart


@login_required
def cart_detail(request):
    cart = _get_or_create_user_cart(request.user)
    items = cart.items.select_related('book').all()
    return render(request, 'cart/cart_detail.html', {'cart': cart, 'items': items})


@login_required
@require_POST
def add_to_cart(request, book_id):
    book = get_object_or_404(Book, id=book_id)
    cart = _get_or_create_user_cart(request.user)

    try:
        quantity = int(request.POST.get('quantity', 1))
    except (ValueError, TypeError):
        quantity = 1

    if quantity < 1:
        messages.error(request, "Quantity must be at least 1.")
        return redirect('cart:cart_detail')

    if book.stock < 1:
        messages.error(request, f"'{book.title}' is currently out of stock.")
        return redirect(request.META.get('HTTP_REFERER', 'cart:cart_detail'))

    cart_item, created = CartItem.objects.get_or_create(
        cart=cart,
        book=book,
        defaults={'quantity': 0}
    )

    new_quantity = cart_item.quantity + quantity

    if new_quantity > book.stock:
        messages.warning(
            request,
            f"Only {book.stock} copy/copies of '{book.title}' available in stock."
        )
        if created:
            cart_item.delete()
        return redirect(request.META.get('HTTP_REFERER', 'cart:cart_detail'))

    cart_item.quantity = new_quantity
    cart_item.save()
    messages.success(request, f"'{book.title}' added to your cart.")
    return redirect('cart:cart_detail')


@login_required
@require_POST
def update_cart_item(request, item_id):
    cart = _get_or_create_user_cart(request.user)
    cart_item = get_object_or_404(CartItem, id=item_id, cart=cart)

    action = request.POST.get('action')

    if action == 'increase':
        new_quantity = cart_item.quantity + 1
    elif action == 'decrease':
        new_quantity = cart_item.quantity - 1
    else:
        try:
            new_quantity = int(request.POST.get('quantity', cart_item.quantity))
        except (ValueError, TypeError):
            messages.error(request, "Invalid quantity provided.")
            return redirect('cart:cart_detail')

    if new_quantity <= 0:
        book_title = cart_item.book.title
        cart_item.delete()
        messages.info(request, f"'{book_title}' removed from your cart.")
        return redirect('cart:cart_detail')

    if new_quantity > cart_item.book.stock:
        messages.warning(
            request,
            f"Cannot exceed available stock ({cart_item.book.stock}) for '{cart_item.book.title}'."
        )
        return redirect('cart:cart_detail')

    cart_item.quantity = new_quantity
    cart_item.save()
    messages.success(request, f"Updated quantity for '{cart_item.book.title}'.")
    return redirect('cart:cart_detail')


@login_required
@require_POST
def remove_from_cart(request, item_id):
    cart = _get_or_create_user_cart(request.user)
    cart_item = get_object_or_404(CartItem, id=item_id, cart=cart)
    book_title = cart_item.book.title
    cart_item.delete()
    messages.info(request, f"'{book_title}' removed from your cart.")
    return redirect('cart:cart_detail')