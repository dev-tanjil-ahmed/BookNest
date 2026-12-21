import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt

from orders.models import Order

from .models import Payment
from .services import (
    ShurjoPayError,
    complete_payment,
    start_payment_session,
    verify_payment,
)


def _client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "127.0.0.1")


@login_required
def payment_choose(request, order_id):
    order = get_object_or_404(Order, id=order_id, user=request.user)

    # A cancelled order must never be payable.
    if order.status == Order.Status.CANCELLED:
        messages.error(request, "This order has been cancelled and can no longer be paid.")
        return redirect("orders:order_detail", order_id=order.id)

    if request.method == "POST":
        method = request.POST.get("method")

        if method not in (Payment.Method.COD, Payment.Method.SHURJOPAY):
            messages.error(request, "Invalid payment method.")
            return redirect("payments:payment_choose", order_id=order.id)

        payment, created = Payment.objects.get_or_create(
            order=order,
            defaults={
                "method": method,
                "amount": order.total_amount,
                "transaction_id": uuid.uuid4().hex,
            },
        )

        if not created:
            if payment.status == Payment.Status.PAID:
                messages.error(request, "This order has already been paid.")
                return redirect("payments:payment_result", payment_id=payment.id)

            if payment.status in (Payment.Status.FAILED, Payment.Status.CANCELLED):
                # Previously the customer was locked out after a failed or
                # cancelled online payment. Start a fresh attempt instead.
                payment.status = Payment.Status.PENDING
                payment.sp_order_id = None
                payment.bank_transaction_id = None
                payment.transaction_id = uuid.uuid4().hex
                payment.save(
                    update_fields=[
                        "status",
                        "sp_order_id",
                        "bank_transaction_id",
                        "transaction_id",
                    ]
                )

        if method == Payment.Method.COD:
            if payment.sp_order_id:
                messages.error(
                    request,
                    "An online payment session already exists for this order.",
                )
                return redirect("payments:payment_result", payment_id=payment.id)

            payment.method = Payment.Method.COD
            payment.amount = order.total_amount
            payment.save(update_fields=["method", "amount"])

            messages.success(request, "Cash on Delivery selected successfully.")
            return redirect("payments:payment_result", payment_id=payment.id)

        # ShurjoPay payment
        if payment.sp_order_id:
            messages.warning(
                request,
                "A ShurjoPay session already exists for this order. "
                "Please complete or verify that transaction before retrying.",
            )
            return redirect("payments:payment_result", payment_id=payment.id)

        payment.method = Payment.Method.SHURJOPAY
        payment.amount = order.total_amount
        payment.save(update_fields=["method", "amount"])

        try:
            checkout_url = start_payment_session(
                order, payment, client_ip=_client_ip(request)
            )
            return redirect(checkout_url)
        except ShurjoPayError as exc:
            messages.error(
                request,
                str(exc) + " Please check the transaction before trying again.",
            )
            return redirect("payments:payment_result", payment_id=payment.id)

    return render(request, "payments/choose.html", {"order": order})


def process_shurjopay_callback(request):
    sp_order_id = request.GET.get("order_id") or request.POST.get("order_id")

    if not sp_order_id:
        messages.error(request, "ShurjoPay order ID was not received.")
        return redirect("/")

    # Only the owner of the order may trigger verification for it.
    payment = (
        Payment.objects.filter(sp_order_id=sp_order_id, order__user=request.user)
        .select_related("order")
        .first()
    )

    if not payment:
        messages.error(request, "Payment record was not found.")
        return redirect("/")

    try:
        verification_data = verify_payment(sp_order_id)
        complete_payment(payment, verification_data)
    except ShurjoPayError as exc:
        messages.error(request, f"Payment verification could not be completed: {exc}")

    return redirect("payments:payment_result", payment_id=payment.id)


@csrf_exempt
@login_required
def payment_callback(request):
    return process_shurjopay_callback(request)


@csrf_exempt
@login_required
def payment_cancel(request):
    # The cancel URL is verified too; a payment is never cancelled without verification.
    return process_shurjopay_callback(request)


@login_required
def payment_result(request, payment_id):
    payment = get_object_or_404(
        Payment.objects.select_related("order"),
        id=payment_id,
        order__user=request.user,
    )
    return render(request, "payments/result.html", {"payment": payment})
