import uuid
from django.views.decorators.csrf import csrf_exempt
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse

from orders.models import Order
from .models import Payment
from .services import (
    start_payment_session,
    verify_payment,
    complete_payment,
    ShurjoPayError,
)


@login_required
def payment_choose(request, order_id):

    order = get_object_or_404(
        Order,
        id=order_id,
        user=request.user
    )

    if request.method == "POST":

        method = request.POST.get("method")

        if method not in [
            Payment.Method.COD,
            Payment.Method.SHURJOPAY
        ]:
            messages.error(request, "Invalid payment method.")
            return redirect("payments:payment_choose", order_id=order.id)

        payment, created = Payment.objects.get_or_create(
            order=order,
            defaults={
                "method": method,
                "amount": order.total_amount,
                "transaction_id": uuid.uuid4().hex,
            }
        )

        if not created and payment.status != Payment.Status.PENDING:
            messages.error(
                request,
                "This order already has a completed payment record."
            )
            return redirect(
                "payments:payment_result",
                payment_id=payment.id
            )

        if method == Payment.Method.COD:

            if payment.sp_order_id:
                messages.error(
                    request,
                    "An online payment session already exists for this order."
                )
                return redirect(
                    "payments:payment_result",
                    payment_id=payment.id
                )

            payment.method = Payment.Method.COD
            payment.amount = order.total_amount
            payment.save(update_fields=["method", "amount"])

            messages.success(
                request,
                "Cash on Delivery selected successfully."
            )

            return redirect(
                "payments:payment_result",
                payment_id=payment.id
            )

        # ShurjoPay payment
        if payment.sp_order_id:
            messages.warning(
                request,
                "A ShurjoPay session already exists for this order. "
                "Please complete or verify that transaction before retrying."
            )
            return redirect(
                "payments:payment_result",
                payment_id=payment.id
            )

        payment.method = Payment.Method.SHURJOPAY
        payment.amount = order.total_amount
        payment.save(update_fields=["method", "amount"])

        try:
            checkout_url = start_payment_session(order, payment)

            return redirect(checkout_url)

        except ShurjoPayError as exc:
            messages.error(
                request,
                str(exc) + " Please check the transaction before trying again."
            )

            return redirect(
                "payments:payment_result",
                payment_id=payment.id
            )

    return render(
        request,
        "payments/choose.html",
        {"order": order}
    )


def process_shurjopay_callback(request):
    sp_order_id = (
        request.GET.get("order_id")
        or request.POST.get("order_id")
    )

    if not sp_order_id:
        messages.error(request, "ShurjoPay order ID was not received.")
        return redirect("/")

    payment = Payment.objects.filter(
        sp_order_id=sp_order_id
    ).select_related("order").first()

    if not payment:
        messages.error(request, "Payment record was not found.")
        return redirect("/")

    try:
        verification_data = verify_payment(sp_order_id)
        complete_payment(payment, verification_data)

    except ShurjoPayError as exc:
        messages.error(
            request,
            f"Payment verification could not be completed: {exc}"
        )

    return redirect(
        "payments:payment_result",
        payment_id=payment.id
    )


@csrf_exempt
@login_required
def payment_callback(request):
    return process_shurjopay_callback(request)

@csrf_exempt
@login_required
def payment_cancel(request):
    # Cancel URL-ও verification ছাড়া payment cancelled করবে না।
    return process_shurjopay_callback(request)


@login_required
def payment_result(request, payment_id):

    payment = get_object_or_404(
        Payment.objects.select_related("order"),
        id=payment_id,
        order__user=request.user
    )

    return render(
        request,
        "payments/result.html",
        {"payment": payment}
    )