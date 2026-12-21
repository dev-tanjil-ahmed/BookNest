def cart_count(request):
    """Expose the number of items in the user's cart to every template (header badge)."""
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return {'cart_count': 0}

    from .models import CartItem
    from django.db.models import Sum

    total = CartItem.objects.filter(cart__user=user, cart__is_active=True).aggregate(
        total=Sum('quantity')
    )['total']
    return {'cart_count': total or 0}
