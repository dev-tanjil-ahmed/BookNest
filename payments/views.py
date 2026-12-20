from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from orders.models import Order
from . import services
from .models import Payment

@login_required
def choose_payment(request, order_id):
    """Payment method বেছে নেওয়ার পেজ (COD বা অনলাইন)।"""
    order = get_object_or_404(Order, id=order_id, user=request.user)

    payment = Payment.objects.filter(order=order).first()
    if payment and payment.status == "paid":
        return redirect("payments:result", payment_id=payment.id)

    context = {"order": order, "amount": services.get_order_info(order)["amount"]}
    return render(request, "payments/choose.html", context)


@login_required
@require_POST
def pay_cod(request, order_id):
    order = get_object_or_404(Order, id=order_id, user=request.user)
    payment = services.prepare_payment(order, "cod")
    return redirect("payments:result", payment_id=payment.id)


@login_required
@require_POST
def pay_online(request, order_id):
    order = get_object_or_404(Order, id=order_id, user=request.user)
    payment = services.prepare_payment(order, "shurjopay")

    if payment.status == "paid":
        return redirect("payments:result", payment_id=payment.id)

    checkout_url = services.start_payment_session(payment, request)
    if checkout_url:
        return redirect(checkout_url)

    payment.status = "failed"
    payment.save()
    return redirect("payments:result", payment_id=payment.id)


@login_required
def payment_result(request, payment_id):
    payment = get_object_or_404(Payment, id=payment_id, order__user=request.user)
    return render(request, "payments/result.html", {"payment": payment})


def payment_callback(request):
    payment = services.find_online_payment(request.GET.get("order_id", ""))
    if payment is None:
        raise Http404("Payment পাওয়া যায়নি")

    services.update_payment_from_shurjopay(payment)
    payment.refresh_from_db()

    if payment.status == "paid":
        messages.success(
            request,
            f"Payment successful! Your order {payment.order.order_number} is confirmed.",
        )
        return redirect("/")

    return redirect("payments:result", payment_id=payment.id)
