import random
import string
from decimal import Decimal

import requests
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from .models import Payment

ORDER_STATUS_AFTER_PAYMENT = "confirmed"


def get_api_url():
    return getattr(settings, "SHURJOPAY_BASE_URL", "https://sandbox.shurjopayment.com/api")


def get_order_info(order):
    return {
        "amount": order.total_amount,
        "name": getattr(order, "full_name", "") or order.user.get_username(),
        "email": getattr(order, "email", "") or order.user.email or "customer@example.com",
        "phone": getattr(order, "phone", "") or "01700000000",
        "address": getattr(order, "address", "") or "Dhaka",
        "city": getattr(order, "city", "") or "Dhaka",
    }


def make_transaction_id(order):
    letters = string.ascii_uppercase + string.digits
    random_part = "".join(random.choice(letters) for _ in range(8))
    return f"BN{order.id}-{random_part}"


def prepare_payment(order, method):
    amount = get_order_info(order)["amount"]
    payment, _ = Payment.objects.get_or_create(
        order=order, defaults={"method": method, "amount": amount}
    )

    if payment.status != "paid":
        payment.method = method
        payment.status = "pending"
        payment.amount = amount
        payment.sp_order_id = ""
        if method == "shurjopay":
            payment.transaction_id = make_transaction_id(order)
        else:
            payment.transaction_id = ""
        payment.save()

    return payment


def get_token():
    data = {
        "username": getattr(settings, "SHURJOPAY_USERNAME", ""),
        "password": getattr(settings, "SHURJOPAY_PASSWORD", ""),
    }
    try:
        response = requests.post(get_api_url() + "/get_token", json=data, timeout=30)
        result = response.json()
    except (requests.RequestException, ValueError):
        return None

    if not isinstance(result, dict) or not result.get("token"):
        return None
    return result


def make_headers(token_info):
    token_type = token_info.get("token_type") or "Bearer"
    return {"Authorization": f"{token_type} {token_info['token']}"}


def start_payment_session(payment, request):
    token_info = get_token()
    if token_info is None:
        return None

    info = get_order_info(payment.order)
    callback_url = request.build_absolute_uri(reverse("payments:callback"))

    data = {
        "prefix": getattr(settings, "SHURJOPAY_PREFIX", "sp"),
        "token": token_info["token"],
        "store_id": str(token_info.get("store_id", "")),
        "return_url": callback_url,
        "cancel_url": callback_url,
        "amount": float(payment.amount),
        "order_id": payment.transaction_id,
        "currency": "BDT",
        "customer_name": info["name"],
        "customer_address": info["address"],
        "customer_email": info["email"],
        "customer_phone": info["phone"],
        "customer_city": info["city"],
        "customer_post_code": "1000",
        "customer_country": "BD",
        "client_ip": request.META.get("REMOTE_ADDR", ""),
    }

    try:
        response = requests.post(
            get_api_url() + "/secret-pay",
            json=data,
            headers=make_headers(token_info),
            timeout=30,
        )
        result = response.json()
    except (requests.RequestException, ValueError):
        return None

    if not isinstance(result, dict) or not result.get("checkout_url"):
        return None

    payment.sp_order_id = result.get("sp_order_id", "")
    payment.save()
    return result["checkout_url"]


def verify_payment(sp_order_id):
    token_info = get_token()
    if token_info is None:
        return None

    try:
        response = requests.post(
            get_api_url() + "/verification",
            json={"order_id": sp_order_id},
            headers=make_headers(token_info),
            timeout=30,
        )
        result = response.json()
    except (requests.RequestException, ValueError):
        return None

    if isinstance(result, list):
        result = result[0] if result else None

    if not isinstance(result, dict):
        return None
    return result


def find_online_payment(sp_order_id):
    if not sp_order_id:
        return None
    return Payment.objects.filter(sp_order_id=sp_order_id, method="shurjopay").first()


def mark_as_paid(payment, result):
    changed = (
        Payment.objects.filter(pk=payment.pk)
        .exclude(status="paid")
        .update(
            status="paid",
            bank_transaction_id=str(result.get("bank_trx_id", "")),
            paid_at=timezone.now(),
        )
    )

    if changed == 1:
        order = payment.order
        order.status = ORDER_STATUS_AFTER_PAYMENT
        order.save()

    return changed == 1


def mark_not_paid(payment, new_status):
    Payment.objects.filter(pk=payment.pk, status="pending").update(status=new_status)


def result_matches_payment(result, payment):
    if result.get("customer_order_id") != payment.transaction_id:
        return False
    try:
        paid_amount = Decimal(str(result.get("amount")))
    except Exception:
        return False
    return paid_amount == payment.amount


def update_payment_from_shurjopay(payment):
    if payment.status == "paid":
        return

    result = verify_payment(payment.sp_order_id)
    if result is None:
        return

    sp_code = str(result.get("sp_code"))

    if sp_code == "1000":
        if result_matches_payment(result, payment):
            mark_as_paid(payment, result)
        else:
            mark_not_paid(payment, "failed")
    elif sp_code == "1002":
        mark_not_paid(payment, "cancelled")
    else:
        mark_not_paid(payment, "failed")
